# Orchestrator library — DFA-based HITL CI/CD orchestrator.
try:
    import fcntl
except ImportError:
    import sys
    from .stubs import fcntl as _stub_fcntl
    sys.modules["fcntl"] = _stub_fcntl
