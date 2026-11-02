"""N9030A 型号标识；截图与其他频谱仪共用文件传输协议。"""

from drivers.keysight_n9020a import KeysightN9020A


class KeysightN9030A(KeysightN9020A):
    MODEL = "N9030A"
