import json
import urllib.request

for url in ['http://127.0.0.1:8000/', 'http://127.0.0.1:8001/health', 'http://127.0.0.1:5173/']:
    with urllib.request.urlopen(url, timeout=2) as resposta:
        if resposta.status != 200:
            raise RuntimeError('Listener indisponivel')
        corpo = resposta.read()
        if url.endswith('/health') and json.loads(corpo).get('status') != 'online':
            raise RuntimeError('Entrada dos agentes indisponivel')
