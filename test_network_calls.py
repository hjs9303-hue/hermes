import socket
import pytest

original_connect = socket.socket.connect
call_log = []

def logged_connect(self, address):
    call_log.append(address)
    return original_connect(self, address)

socket.socket.connect = logged_connect

# Run the tests programmatically
exit_code = pytest.main(['-x', 'tests/unit/providers/', '-q', '--tb=no'])
print(f'Exit code: {exit_code}')
print(f'Network calls attempted: {len(call_log)}')
for c in call_log[:5]:
    print(f'  -> {c}')