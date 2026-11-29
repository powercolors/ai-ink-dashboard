"""Authenticated local-network discovery; broadcasts never contain credentials."""
import hashlib
import hmac
import json
import re
import socket
import threading

PROTOCOL = 'ai-kindle-v1'


def pairing_key(session):
    return hmac.new(session.encode(), b'kindle-discovery-v1', hashlib.sha256).hexdigest()


def answer(raw, key, port):
    try:
        request = json.loads(raw)
        nonce = request.get('nonce', '')
        if request.get('protocol') != PROTOCOL or not isinstance(nonce, str) or not re.fullmatch('[a-f0-9]{32}', nonce):
            return None
        signature = hmac.new(bytes.fromhex(key), (PROTOCOL + '\n' + nonce + '\n' + str(port)).encode(), hashlib.sha256).hexdigest()
        return json.dumps({'protocol': PROTOCOL, 'nonce': nonce, 'port': port, 'signature': signature}).encode()
    except (ValueError, AttributeError, TypeError):
        return None


def start_discovery(session, port, discovery_port=8789, bind_host='0.0.0.0'):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((bind_host, discovery_port))
    key = pairing_key(session)
    def run():
        while True:
            try:
                raw, source = sock.recvfrom(512)
                response = answer(raw, key, port)
                if response:
                    sock.sendto(response, source)
            except OSError:
                return
    threading.Thread(target=run, daemon=True).start()
    return sock
