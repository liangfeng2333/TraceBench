"""随包分发的网络 VISA 后端，补齐 VXI-11 的 Remote/Local 操作。"""


class PythonNetworkResource:
    def __init__(self, resource):
        self._resource = resource

    def __getattr__(self, name):
        return getattr(self._resource, name)

    def __setattr__(self, name, value):
        if name == '_resource':
            object.__setattr__(self, name, value)
        else:
            # 自定义步骤修改终止符、分块大小等 PyVISA 属性时也作用到真实会话。
            setattr(self._resource, name, value)

    @property
    def timeout(self):
        return self._resource.timeout

    @timeout.setter
    def timeout(self, value):
        self._resource.timeout = value

    def control_ren(self, mode):
        from pyvisa.constants import RENLineOperation
        from pyvisa_py.tcpip import TCPIPInstrVxi11

        session = self._resource.visalib.sessions[self._resource.session]
        if not isinstance(session, TCPIPInstrVxi11):
            return self._resource.control_ren(mode)
        # PyVISA-py 0.7.2 已实现底层 RPC，但未将此操作接到 control_ren。
        if mode == RENLineOperation.asrt_address:
            operation = session.interface.device_remote
        elif mode == RENLineOperation.deassert_gtl:
            operation = session.interface.device_local
        else:
            raise ValueError(f"内置 VXI-11 后端不支持此 Remote/Local 模式：{mode}")
        error = operation(session.link, 0, session.lock_timeout, session._io_timeout)
        if error:
            raise ConnectionError(f"仪器 Remote/Local 操作返回 VXI-11 错误 {error}")


class PythonNetworkResourceManager:
    def __init__(self):
        import pyvisa

        self._manager = pyvisa.ResourceManager("@py")

    @property
    def visalib(self):
        return self._manager.visalib

    def list_resources(self, query):
        return self._manager.list_resources(query)

    def open_resource(self, resource_name, **kwargs):
        return PythonNetworkResource(self._manager.open_resource(resource_name, **kwargs))

    def close(self):
        self._manager.close()
