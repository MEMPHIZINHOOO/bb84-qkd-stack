#!/usr/bin/env python3

import sys
import os
import subprocess
import datetime

CERTS_DIR = 'certs'


def gerar_cert(nome: str):
    os.makedirs(CERTS_DIR, exist_ok=True)

    key_file = os.path.join(CERTS_DIR, f'{nome}.key')
    crt_file = os.path.join(CERTS_DIR, f'{nome}.crt')

    if os.path.exists(key_file) and os.path.exists(crt_file):
        print(f'Certificado {nome} ja existe em {CERTS_DIR}/.')
        resp = input('Gerar novo? (s/N): ').strip().lower()
        if resp != 's':
            print('A manter certificado existente.')
            return

    print(f'A gerar chave privada e certificado para {nome}...')

    subprocess.run([
        'openssl', 'ecparam',
        '-name', 'secp384r1',
        '-genkey', '-noout',
        '-out', key_file
    ], check=True)

    subprocess.run([
        'openssl', 'req',
        '-new', '-x509',
        '-key', key_file,
        '-out', crt_file,
        '-days', '3650',
        '-subj', f'/CN=QKD-{nome.upper()}/O=QKD-System/OU=BRISA',
        '-sha256',
    ], check=True)

    print(f'')
    print(f'Certificado gerado:')
    print(f'  Chave privada : {key_file}  (NUNCA partilhar!)')
    print(f'  Certificado   : {crt_file}  (enviar ao parceiro)')
    print(f'')

    result = subprocess.run([
        'openssl', 'x509', '-in', crt_file,
        '-fingerprint', '-sha256', '-noout'
    ], capture_output=True, text=True)
    print(f'Fingerprint SHA-256 (verificar com parceiro ao telefone):')
    print(f'  {result.stdout.strip()}')
    print(f'')
    print(f'Proximos passos:')
    print(f'  1. Enviar {crt_file} ao parceiro (pen, email cifrado)')
    print(f'  2. Receber o .crt do parceiro e guardar em {CERTS_DIR}/')
    print(f'  3. Verificar o fingerprint ao telefone antes de usar')


def verificar_par(nome_local: str):
    parceiro = 'bob' if nome_local == 'alice' else 'alice'
    crt_parceiro = os.path.join(CERTS_DIR, f'{parceiro}.crt')
    if os.path.exists(crt_parceiro):
        result = subprocess.run([
            'openssl', 'x509', '-in', crt_parceiro,
            '-fingerprint', '-sha256', '-noout',
            '-subject', '-dates', '-noout'
        ], capture_output=True, text=True)
        print(f'Certificado do parceiro ({parceiro}) encontrado:')
        for line in result.stdout.strip().split('\n'):
            print(f'  {line}')
    else:
        print(f'AVISO: Certificado do parceiro nao encontrado: {crt_parceiro}')
        print(f'Nao sera possivel ligar com TLS ate receber o certificado do parceiro.')


if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] not in ('alice', 'bob'):
        print('Uso: python gerar_certificados.py alice|bob')
        sys.exit(1)

    nome = sys.argv[1]
    gerar_cert(nome)
    verificar_par(nome)
