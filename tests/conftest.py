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

    class _ContractMod:
        Contract = _Contract

    class _WriteDec:
        def __call__(self, fn):
            return fn

        @staticmethod
        def payable(fn):
            return fn

    class _Public:
        write = _WriteDec()

        @staticmethod
        def view(fn):
            return fn

    class _Message:
        sender_address = _Address("0x" + "11" * 20)
        value = 0
        timestamp = 1797260000
        raw = None

    _transfers = []

    class _Account:
        def __init__(self, addr):
            self.addr = addr

        def emit_transfer(self, amount: int):
            _transfers.append((self.addr.as_hex.lower(), int(amount)))

    class _Chain:
        Account = _Account
        emitted_transfers = _transfers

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

    gl_mod.Contract = _Contract
    gl_mod.contract = _ContractMod
    gl_mod.public = _Public
    gl_mod.message = _Message
    gl_mod.chain = _Chain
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
