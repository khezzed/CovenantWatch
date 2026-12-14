import sys
import types


class _UserError(Exception):
    pass


class _Address:
    def __init__(self, hex_str: str):
        if not isinstance(hex_str, str) or not hex_str.startswith("0x") or len(hex_str) != 42:
            raise ValueError("Invalid address")
        self.as_hex = hex_str

    def __eq__(self, other):
        return isinstance(other, _Address) and self.as_hex.lower() == other.as_hex.lower()

    def __hash__(self):
        return hash(self.as_hex.lower())


class _TreeMap(dict):
    def __class_getitem__(cls, _item):
        return cls


class _DynArray(list):
    def __class_getitem__(cls, _item):
        return cls


class _Return:
    def __init__(self, calldata):
        self.calldata = calldata


def install_genlayer_mock():
    if "genlayer" in sys.modules:
        return
    gl_mod = types.ModuleType("genlayer")
    gl_types = types.ModuleType("genlayer.types")
    gl_storage = types.ModuleType("genlayer.storage")

    class _Contract:
        pass

    class _Public:
        @staticmethod
        def write(fn):
            return fn

        @staticmethod
        def view(fn):
            return fn

    class _Message:
        sender_address = _Address("0x" + "11" * 20)

    class _VM:
        UserError = _UserError
        Result = object
        Return = _Return

        @staticmethod
        def run_nondet(leader_fn, validator_fn):
            res = leader_fn()
            assert validator_fn(_Return(res)) is True
            return res

    class _Web:
        @staticmethod
        def get(url):
            raise RuntimeError("Mock web.get not patched")

    class _Nondet:
        web = _Web

        @staticmethod
        def exec_prompt(prompt, response_format="json"):
            raise RuntimeError("Mock exec_prompt not patched")

    class _ContractMod:
        Contract = _Contract

    gl_mod.Contract = _Contract
    gl_mod.contract = _ContractMod
    gl_mod.public = _Public
    gl_mod.message = _Message
    gl_mod.vm = _VM
    gl_mod.nondet = _Nondet

    gl_types.u256 = int
    gl_types.Address = _Address
    gl_types.allow_storage = lambda cls: cls
    gl_types.__all__ = ["u256", "Address", "allow_storage"]

    gl_storage.TreeMap = _TreeMap
    gl_storage.DynArray = _DynArray
    gl_storage.allow = lambda cls: cls
    gl_mod.storage = gl_storage

    sys.modules["genlayer"] = gl_mod
    sys.modules["genlayer.types"] = gl_types
    sys.modules["genlayer.storage"] = gl_storage


install_genlayer_mock()
