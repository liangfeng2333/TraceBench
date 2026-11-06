"""发布自检：只连接本机临时 VXI-11 服务，不接触现场仪器。"""

import socketserver
import threading


def check_python_vxi11():
    from pyvisa_py.protocols import rpc
    from drivers.python_visa_backend import PythonNetworkResourceManager
    from drivers.scpi_instrument import ScpiInstrument

    payload = bytes(range(256)) * 257
    commands, operations = [], []

    class Core(rpc.Server):
        def __init__(self):
            super().__init__('127.0.0.1', 395183, 1, 0)
            self.pending = b''
            self.command = b''

        def handle_10(self):
            self.unpacker.unpack_int()
            self.unpacker.unpack_bool()
            self.unpacker.unpack_uint()
            assert self.unpacker.unpack_string() == b'inst0'
            self.turn_around()
            for value in (0, 1, 0, 4096):
                self.packer.pack_uint(value)

        def handle_11(self):
            for _ in range(3):
                self.unpacker.unpack_uint()
            flags = self.unpacker.unpack_uint()
            data = self.unpacker.unpack_opaque()
            self.turn_around()
            self.command += data
            if flags & 8:
                command = self.command.decode('ascii').strip()
                commands.append(command)
                self.command = b''
                if command == '*IDN?':
                    self.pending = b'AUTOTESTING,VXI11-SELF-TEST,1,1.0\n'
                elif command == 'READ?':
                    self.pending = b'-35.125\n'
                elif command == 'DATA?':
                    size = str(len(payload)).encode('ascii')
                    self.pending = b'#' + str(len(size)).encode('ascii') + size + payload
                elif command.endswith('?'):
                    self.pending = b'0\n'
            self.packer.pack_int(0)
            self.packer.pack_uint(len(data))

        def handle_12(self):
            self.unpacker.unpack_uint()
            size = self.unpacker.unpack_uint()
            for _ in range(4):
                self.unpacker.unpack_uint()
            self.turn_around()
            data, self.pending = self.pending[:size], self.pending[size:]
            self.packer.pack_int(0)
            self.packer.pack_int(1 if self.pending else 4)
            self.packer.pack_opaque(data)

        def handle_16(self):
            self.remote_local('remote')

        def handle_17(self):
            self.remote_local('local')

        def remote_local(self, operation):
            for _ in range(4):
                self.unpacker.unpack_uint()
            self.turn_around()
            operations.append(operation)
            self.packer.pack_int(0)

        def handle_23(self):
            self.unpacker.unpack_uint()
            self.turn_around()
            self.packer.pack_int(0)

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            core = Core()
            self.request.settimeout(10)
            while True:
                try:
                    message = rpc._recvrecord(self.request, None)
                except (EOFError, OSError):
                    return
                rpc._sendrecord(self.request, core.handle(message))

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True

    with Server(('127.0.0.1', 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        manager = PythonNetworkResourceManager()
        resource = None
        try:
            # 只有自检使用指定的本机临时核心端口，正式连接仍使用标准 inst0。
            resource = manager.open_resource(
                f'TCPIP0::127.0.0.1,{server.server_address[1]}::inst0::INSTR', timeout=2000)
            assert type(manager.visalib).__module__ == 'pyvisa_py.highlevel'
            instrument = ScpiInstrument(resource)
            assert instrument.identity.model == 'VXI11-SELF-TEST'
            instrument.write('FREQ 1000000000')
            assert instrument.query_float('READ?') == -35.125
            resource.timeout = 4000
            assert resource.timeout == 4000
            binary = resource.query_binary_values('DATA?', datatype='B', container=bytes, expect_termination=False)
            assert binary == payload
            instrument.enter_remote()
            instrument.return_to_local()
            assert operations == ['remote', 'local']
            return {'backend': type(manager.visalib).__module__, 'protocol': 'VXI-11',
                    'identity': instrument.identity.raw, 'binary_bytes': len(binary),
                    'commands': commands, 'remote_local': operations}
        finally:
            if resource is not None:
                resource.close()
            manager.close()
            server.shutdown()
            thread.join(timeout=5)
