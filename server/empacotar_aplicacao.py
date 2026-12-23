"""ZIP de codigo por lista permitida; nunca inclui a instalacao real."""
import hashlib
import io
import os
from pathlib import Path
import zipfile

from database import BASE_DIR, DATA_DIR
from gerenciar_agentes import criar_arquivo_protegido


def montar():
    caminhos = [BASE_DIR / p for p in ['Dockerfile','compose.yaml','requirements.txt','.dockerignore','.gitignore']]
    for pasta, extensoes in [('server',{'.py','.ps1'}),('collector',{'.ps1','.vbs'}),('docker',{'.py','.conf'}),
                              ('dashboard/src',{'.tsx','.ts','.css'}),('dashboard/public',{'.svg'})]:
        caminhos.extend(p for p in (BASE_DIR / pasta).rglob('*') if p.is_file() and p.suffix in extensoes
                        and not any(parte in {'__pycache__','node_modules','dist'} for parte in p.parts))
    caminhos.extend(BASE_DIR / 'dashboard' / p for p in ['package.json','package-lock.json','index.html',
        'vite.config.ts','tsconfig.json','tsconfig.app.json','tsconfig.node.json'])
    caminhos.append(BASE_DIR / 'docs/OUTRAS-EMPRESAS.md')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(set(caminhos)):
            if p.is_symlink() or not p.resolve().is_relative_to(BASE_DIR.resolve()):
                raise ValueError('Arquivo fora do projeto')
            z.writestr(p.relative_to(BASE_DIR).as_posix(),p.read_bytes())
        z.writestr('LEIA-ME.txt', ('Inventario - instalacoes independentes por empresa\n\n'
            'Extraia inteiro. Requer Docker Desktop em modo Linux.\n'
            'Siga docs/OUTRAS-EMPRESAS.md e execute server/preparar-empresa.ps1\n'
            'com o nome da empresa e o IPv4 LAN do servidor de destino.\n'
            'O pacote contem codigo; cada instalacao cria dados e chaves novos.\n'
            'O preparador gera senha aleatoria em arquivo privado.\n'
            'Uso em LAN/VPN, com HTTP assinado.\n').encode())
    return buffer.getvalue()


if __name__ == '__main__':
    from datetime import datetime
    destino = DATA_DIR / 'pacotes/aplicacao' / ('Inventario-Outras-Empresas-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '.zip')
    destino.parent.mkdir(parents=True,exist_ok=True)
    conteudo = montar()
    with os.fdopen(criar_arquivo_protegido(destino),'wb') as arquivo: arquivo.write(conteudo)
    print(destino)
    print('SHA-256:',hashlib.sha256(conteudo).hexdigest())
