#!/usr/bin/env python3

import os
import json
import hashlib
import hmac
import math
import time
import threading
from datetime import datetime

import tkinter as tk
from tkinter import filedialog, messagebox, Toplevel, ttk
import ssl

try:
    import matplotlib
    matplotlib.use('TkAgg')
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    HAS_MPL = True
except ImportError:
    HAS_MPL = False

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    HAS_CRYPTO = True
except ImportError:
    HAS_CRYPTO = False

from qkd_channel import (
    QKDChannel,
    MSG_CASCADE_PARITY_RESP,
    MSG_KEYGEN_START, MSG_KEYGEN_ROUND, MSG_KEYGEN_BOB_READY,
    MSG_KEYGEN_SIFT, MSG_KEYGEN_QBER, MSG_KEYGEN_DONE, MSG_KEYGEN_KEY_OK,
    MSG_KEYGEN_VERIFY,
    MSG_FILE_HEADER, MSG_FILE_CHUNK, MSG_FILE_END, MSG_FILE_ACK,
)
from qkd_cascade_channel import (
    TcpCascadeChannel, AliceCascadeServer,
    apply_privacy_amplification, choose_pa_algorithm, run_cascade_bob,
)
from cascade.key import Key

from bob_workflow import BobWorkflow
from alice_sift_synchronized import alice_sift_synchronized
from Bob_Control.models.state import current_round_data, round_data_lock
from Bob_Control.models.config import (
    QKD_MODE, ALICE_ROUND_BITS,
    TARGET_SIFTED_BITS, TARGET_BOB_DETECTIONS,
)
from qkd_bb84 import estimate_qber_from_sample

HAS_HARDWARE = (QKD_MODE == 'hardware')
ALICE_BIT_COUNT = ALICE_ROUND_BITS
BOB_DELAY = 28.5558e-6
POST_SIFT_MIN_BITS = 300
QBER_SAMPLE_RATIO = 0.1
MAX_QBER = 0.11

def alice_generate_key_set(round_num, bit_count=ALICE_BIT_COUNT):
    import sqlite3
    db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           'BRISA_3S1D_keys.db')
    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()
        c.execute("SELECT key, base, decoy FROM keysets "
                  "WHERE key IS NOT NULL AND key != '' ORDER BY id")
        rows = c.fetchall()
        conn.close()
    except Exception as _db_err:
        rows = []
        print(f'[ALICE-DB] AVISO: falha ao ler CAT DB: {_db_err}')

    if not rows:
        if QKD_MODE == 'hardware':
            raise RuntimeError(f'CAT DB vazia ou nao encontrada: {db_path}')
        import random
        rng = random.Random(round_num)
        return {
            'key': ''.join(rng.choice('01') for _ in range(bit_count)),
            'base': ''.join(rng.choice('01') for _ in range(bit_count)),
            'decoy': '1' * bit_count,
        }

    key = base = decoy = ''
    i = (round_num - 1) % len(rows)
    while len(key) < bit_count:
        r = rows[i % len(rows)]
        key += r[0]; base += r[1]; decoy += r[2]
        i += 1

    print(f'[ALICE-DB] {QKD_MODE}: {len(rows)} keysets x {len(rows[0][0])} bits = {bit_count} bits')
    return {'key': key[:bit_count], 'base': base[:bit_count], 'decoy': decoy[:bit_count]}


ACCOUNTS = {
    'ALICE': {
        'pw_hash': 'eef8912945e49b926d709e27c662335f51a0525b97ec2c11843cc8d3b622eae7',
        'role':    'alice',
        'display': 'Alice',
    },
    'BOB': {
        'pw_hash': 'bb21e571b7841e9c357e169a3fb5e7da934f4560d5837d301270823a7209bc2a',
        'role':    'bob',
        'display': 'Bob',
    },
}

def _check_credentials(username, password):
    account = ACCOUNTS.get(username.strip().upper())
    if account is None:
        hashlib.sha256(password.encode()).hexdigest()
        return None
    pw_hash = hashlib.sha256(password.encode()).hexdigest()
    if hmac.compare_digest(pw_hash, account['pw_hash']):
        return account
    return None


BG       = '#0B0E11'
BG_PANEL = '#1E2329'
BG_CARD  = '#252932'
BG_IN    = '#2C3540'
ACCENT   = '#00A884'
ACCENT2  = '#06CF9C'
C_PRI    = '#E9EDEF'
C_SEC    = '#8696A0'
C_WARN   = '#F39C12'
C_ERR    = '#F15C6D'
C_OK     = '#27AE60'
BORDER   = '#313D45'
F_UI     = 'Segoe UI'
F_MONO   = 'Consolas'

MAX_KEYS   = 200
RAW_SIZE   = ALICE_BIT_COUNT
CHUNK_SIZE = 1_048_576

def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            blk = f.read(1 << 20)
            if not blk:
                break
            h.update(blk)
    return h.hexdigest()


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _chunk_nonce(base, idx):
    return hashlib.sha256(base + idx.to_bytes(4, 'big')).digest()[:12]


def _bits_to_key(bits, n=32):
    needed = n * 8
    if len(bits) < needed:
        reps = (needed + len(bits) - 1) // len(bits)
        bits = (bits * reps)[:needed]
    else:
        bits = bits[:needed]
    return int(bits, 2).to_bytes(n, 'big')


def _fmt_size(n):
    for u in ('B', 'KB', 'MB', 'GB'):
        if n < 1024:
            return f'{n:.1f} {u}'
        n /= 1024
    return f'{n:.1f} TB'


def _filter_signal_base_match(raw_bits, bases_a, bases_b, decoy):
    n = min(len(raw_bits), len(bases_a), len(bases_b), len(decoy))
    return ''.join(
        raw_bits[i]
        for i in range(n)
        if decoy[i] == '1' and bases_a[i] == bases_b[i]
    )

def mkbtn(parent, text, cmd, bg=ACCENT, fg='white', w=None, fs=9):
    kw = dict(text=text, command=cmd, bg=bg, fg=fg,
              font=(F_UI, fs, 'bold'), relief=tk.FLAT,
              activebackground=ACCENT2, cursor='hand2', padx=8, pady=4)
    if w:
        kw['width'] = w
    return tk.Button(parent, **kw)


def mklbl(parent, text, fg=C_SEC, fs=9, **kw):
    return tk.Label(parent, text=text, bg=BG_CARD,
                    fg=fg, font=(F_UI, fs), **kw)


def mklf(parent, title):
    return tk.LabelFrame(parent, text=title,
                         font=(F_UI, 8, 'bold'),
                         bg=BG_CARD, fg=C_PRI, bd=1, relief=tk.GROOVE)


class LogBox(tk.Frame):
    def __init__(self, parent, height=10, **kw):
        super().__init__(parent, bg=BG_CARD, **kw)
        self._t = tk.Text(self, height=height, bg='#0D1117', fg=C_PRI,
                          font=(F_MONO, 8), state=tk.DISABLED, wrap=tk.WORD)
        sb = tk.Scrollbar(self, command=self._t.yview)
        self._t.config(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self._t.pack(fill=tk.BOTH, expand=True)
        for tag, col in [('ok',   C_OK),   ('err',  C_ERR),
                         ('warn', C_WARN), ('info', ACCENT),
                         ('tls',  '#7EB8F7'), ('hw', '#E8A020')]:
            self._t.tag_config(tag, foreground=col)

    def log(self, msg, tag=''):
        ts = datetime.now().strftime('%H:%M:%S')
        self._t.configure(state=tk.NORMAL)
        self._t.insert(tk.END, f'[{ts}] {msg}\n', tag or '')
        self._t.see(tk.END)
        self._t.configure(state=tk.DISABLED)


class KeyGrid(tk.Frame):
    COLS, ROWS, CW, CH = 20, 10, 30, 20

    def __init__(self, parent, **kw):
        super().__init__(parent, bg=BG_CARD, **kw)
        self._keys = [None] * MAX_KEYS
        self._cvs = tk.Canvas(self, bg=BG_CARD, highlightthickness=0,
                               width=self.COLS * self.CW + 4,
                               height=self.ROWS * self.CH + 4)
        self._cvs.pack(padx=4, pady=2)
        self._rects, self._txts = [], []
        for idx in range(MAX_KEYS):
            r, c = idx // self.COLS, idx % self.COLS
            x0, y0 = c * self.CW + 2, r * self.CH + 2
            x1, y1 = x0 + self.CW - 2, y0 + self.CH - 2
            rect = self._cvs.create_rectangle(x0, y0, x1, y1,
                                               fill='#1A1F2B', outline=BORDER)
            txt  = self._cvs.create_text((x0+x1)//2, (y0+y1)//2,
                                          text=str(idx+1),
                                          font=(F_MONO, 6), fill=C_SEC)
            self._rects.append(rect)
            self._txts.append(txt)

    def add_key(self, index, bits, ok=True):
        if 0 <= index < MAX_KEYS:
            self._keys[index] = bits
            self._cvs.itemconfig(self._rects[index],
                                 fill='#0D2818' if ok else '#2B0E0E')
            self._cvs.itemconfig(self._txts[index],
                                 text=str(index+1),
                                 fill=C_OK if ok else C_ERR)

    def clear(self):
        self._keys = [None] * MAX_KEYS
        for i in range(MAX_KEYS):
            self._cvs.itemconfig(self._rects[i], fill='#1A1F2B')
            self._cvs.itemconfig(self._txts[i], text=str(i+1), fill=C_SEC)

    def count(self):
        return sum(1 for k in self._keys if k is not None)


class QBERWindow(Toplevel):
    def __init__(self, parent, qber_hist, err_hist):
        super().__init__(parent)
        self.title('QBER - Setup Optico')
        self.configure(bg=BG)
        self.geometry('820x490')
        if not HAS_MPL:
            tk.Label(self, text='pip install matplotlib',
                     bg=BG, fg=C_ERR, font=(F_UI, 12)).pack(expand=True)
            return
        fig = Figure(figsize=(8, 4.2), dpi=100, facecolor=BG)
        ax  = fig.add_subplot(111)
        ax.set_facecolor('#0D1117')
        for sp in ax.spines.values():
            sp.set_color(BORDER)
        ax.tick_params(colors=C_SEC, labelsize=8)
        ax.xaxis.label.set_color(C_SEC)
        ax.yaxis.label.set_color(C_SEC)
        if qber_hist:
            rounds = [d[0] for d in qber_hist]
            qbers  = [d[1] * 100 for d in qber_hist]
            ax.plot(rounds, qbers, color=ACCENT, marker='o',
                    markersize=4, linewidth=1.6, label='QBER (%)')
        ax.axhline(y=11, color=C_ERR, linestyle=':', linewidth=1,
                   label='Limite BB84 (11%)')
        ax.set_xlabel('Ronda', fontsize=9)
        ax.set_ylabel('QBER (%)', fontsize=9)
        ax.set_title('QBER por Ronda  |  Setup Optico Real',
                     fontsize=10, color=C_PRI)
        ax.legend(fontsize=8, facecolor=BG_PANEL,
                  labelcolor=C_PRI, edgecolor=BORDER)
        ax.grid(True, color=BORDER, alpha=0.4, linewidth=0.5)
        cvs = FigureCanvasTkAgg(fig, master=self)
        cvs.draw()
        cvs.get_tk_widget().pack(fill=tk.BOTH, expand=True)

class BobOutputDialog(Toplevel):

    def __init__(self, parent, result: dict, stats_text: str):
        super().__init__(parent)
        self.title('Output TimeTagger - Verificar antes de Cascade')
        self.configure(bg=BG)
        self.geometry('780x580')
        self.grab_set()
        self._confirmed = False

        tk.Label(self,
                 text='Output do TimeTagger  |  Verificar antes de Cascade + PA',
                 font=(F_UI, 12, 'bold'), bg=BG, fg=C_OK).pack(pady=12)

        frm = tk.Frame(self, bg=BG_CARD, padx=6, pady=6)
        frm.pack(fill=tk.BOTH, expand=True, padx=14, pady=4)
        txt = tk.Text(frm, bg='#0D1117', fg=C_PRI,
                      font=(F_MONO, 9), state=tk.DISABLED, wrap=tk.WORD)
        sb  = tk.Scrollbar(frm, command=txt.yview)
        txt.config(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.pack(fill=tk.BOTH, expand=True)
        txt.configure(state=tk.NORMAL)
        txt.insert(tk.END, stats_text)
        txt.configure(state=tk.DISABLED)

        sifted = result.get('sifted_key', '')
        kf = tk.LabelFrame(self,
                           text=' Sifted Key (primeiros 128 bits) ',
                           font=(F_UI, 8, 'bold'),
                           bg=BG, fg=C_PRI, bd=1, relief=tk.GROOVE)
        kf.pack(fill=tk.X, padx=14, pady=4)
        preview = sifted[:128] + ('...' if len(sifted) > 128 else '') \
                  if sifted else '(sem bits sifted)'
        tk.Label(kf, text=preview,
                 font=(F_MONO, 8), bg=BG, fg=ACCENT,
                 wraplength=720, justify='left').pack(padx=8, pady=6)

        bf = tk.Frame(self, bg=BG)
        bf.pack(fill=tk.X, padx=14, pady=12)
        mkbtn(bf, 'Continuar para Cascade + PA',
              self._on_continue, fs=10).pack(side=tk.LEFT, padx=6)
        mkbtn(bf, 'Cancelar esta ronda',
              self._on_cancel, bg=C_ERR, w=18).pack(side=tk.LEFT, padx=6)

    def _on_continue(self):
        self._confirmed = True
        self.destroy()

    def _on_cancel(self):
        self._confirmed = False
        self.destroy()

    def confirmed(self):
        return self._confirmed

class FileReceiver:
    def __init__(self): self._reset()

    def _reset(self):
        self._meta = None; self._chunks = {}
        self._base_nonce = None; self._aes = None
        self._active = False; self._error = None

    def start(self, meta, key):
        self._reset()
        self._meta       = meta
        self._base_nonce = bytes.fromhex(meta['nonce_base_hex'])
        self._aes        = AESGCM(key)
        self._active     = True

    @property
    def active(self): return self._active

    def add_chunk(self, payload):
        if not self._active: return
        idx   = int.from_bytes(payload[:4], 'big')
        nonce = _chunk_nonce(self._base_nonce, idx)
        try:
            self._chunks[idx] = self._aes.decrypt(nonce, payload[4:], None)
        except Exception as e:
            self._error  = f'AES-GCM falhou chunk {idx}: {e}'
            self._active = False

    def finish(self, recv_dir):
        if not self._active:
            return False, self._error or 'Recetor inactivo'
        meta = self._meta
        n    = meta['num_chunks']
        if len(self._chunks) != n:
            return False, f'Faltam {n - len(self._chunks)} chunks'
        data = b''.join(self._chunks[i] for i in range(n))
        if len(data) != meta['filesize']:
            return False, 'Tamanho errado'
        if _sha256_bytes(data) != meta['sha256_plaintext']:
            return False, 'SHA-256 errado - dados corrompidos!'
        out = os.path.join(recv_dir, meta['filename'])
        if os.path.exists(out):
            base, ext = os.path.splitext(meta['filename'])
            out = os.path.join(
                recv_dir,
                f'{base}_{datetime.now().strftime("%H%M%S")}{ext}'
            )
        with open(out, 'wb') as f:
            f.write(data)
        self._reset()
        return True, os.path.basename(out)

class App:
    def __init__(self, root):
        self.root = root
        self.root.title('QKD Crypto Transfer')
        self.root.geometry('440x540')
        self.root.configure(bg=BG)
        self.root.resizable(False, False)

        self.role      = None
        self.username  = None
        self.channel   = None
        self.connected = False

        self._keygen_active = False
        self._stop_ev    = threading.Event()
        self._sift_ev    = threading.Event()
        self._sift_data  = None
        self._keyok_ev   = threading.Event()
        self._keyok_data = {}
        self._ready_ev   = threading.Event()
        self._ready_data = {}
        self._qber_ev     = threading.Event()
        self._qber_data   = {}
        self._verify_ev   = threading.Event()
        self._verify_data = {}

        self._alice_raw_a   = None
        self._alice_bases_a = None
        self._alice_decoy   = None
        self._alice_key_material = None
        self._alice_round = None
        self._alice_round_qber = None
        self._alice_block_qber = None

        self._bob_wf = None

        self._bank     = []
        self._bank_idx = 0
        self._qber_hist = []

        self._alice_cas  = None
        self._bob_cas_ch = None

        self._file_recv        = FileReceiver()
        self._file_recv_dir_fn = lambda: os.getcwd()
        self._file_ack_ev      = threading.Event()
        self._file_ack_data    = {}

        self._login_screen()


    def _ui(self, fn, *a, **kw):
        self.root.after(0, lambda: fn(*a, **kw))

    def _log(self, msg, tag=''):
        if hasattr(self, '_log_main'):
            self._ui(self._log_main.log, msg, tag)

    def _sv(self, attr, val):
        v = getattr(self, attr, None)
        if v:
            self._ui(v.set, val)


    def _login_screen(self):
        for w in self.root.winfo_children():
            w.destroy()

        hdr = tk.Frame(self.root, bg=BG_PANEL, height=110)
        hdr.pack(fill=tk.X)
        hdr.pack_propagate(False)
        tk.Label(hdr, text='QKD', font=(F_UI, 28, 'bold'),
                 bg=BG_PANEL, fg=ACCENT).pack(pady=(20, 0))
        tk.Label(hdr, text='Crypto Transfer',
                 font=(F_UI, 11), bg=BG_PANEL, fg=C_SEC).pack()

        outer = tk.Frame(self.root, bg=BG)
        outer.pack(expand=True, fill=tk.BOTH, padx=40, pady=16)
        card = tk.Frame(outer, bg=BG_CARD, padx=30, pady=24)
        card.pack(expand=True, fill=tk.BOTH)

        tk.Label(card, text='Autenticacao', font=(F_UI, 13, 'bold'),
                 bg=BG_CARD, fg=C_PRI).pack(pady=(0, 16))

        tk.Label(card, text='Utilizador', bg=BG_CARD,
                 fg=C_SEC, font=(F_UI, 9)).pack(anchor='w')
        self._user_var = tk.StringVar()
        user_e = tk.Entry(card, textvariable=self._user_var,
                          bg=BG_IN, fg=C_PRI, bd=0,
                          font=(F_MONO, 11), insertbackground=ACCENT)
        user_e.pack(fill=tk.X, ipady=6, pady=(2, 10))
        user_e.focus_set()

        tk.Label(card, text='Password', bg=BG_CARD,
                 fg=C_SEC, font=(F_UI, 9)).pack(anchor='w')
        self._pw_var = tk.StringVar()
        pw_e = tk.Entry(card, textvariable=self._pw_var, show='*',
                        bg=BG_IN, fg=C_PRI, bd=0,
                        font=(F_MONO, 11), insertbackground=ACCENT)
        pw_e.pack(fill=tk.X, ipady=6, pady=(2, 6))

        self._show_pw = tk.BooleanVar(value=False)
        def _toggle():
            pw_e.config(show='' if self._show_pw.get() else '*')
        tk.Checkbutton(card, text='Mostrar password',
                       variable=self._show_pw, command=_toggle,
                       bg=BG_CARD, fg=C_SEC, selectcolor=BG_IN,
                       activebackground=BG_CARD,
                       font=(F_UI, 8)).pack(anchor='w', pady=(0, 12))

        self._login_err = tk.StringVar()
        tk.Label(card, textvariable=self._login_err,
                 bg=BG_CARD, fg=C_ERR,
                 font=(F_UI, 9), wraplength=320).pack(pady=(0, 8))

        hw_label = 'MOCK' if not HAS_HARDWARE else 'RIGOL + TimeTagger'
        mkbtn(card, 'ENTRAR', self._do_login, fs=11).pack(fill=tk.X, ipady=4)

        self.root.bind('<Return>', lambda e: self._do_login())

        tk.Label(card,
                 text=f'TLS 1.3  |  {hw_label}',
                 bg=BG_CARD, fg=BORDER, font=(F_UI, 7)).pack(pady=(16, 0))

    def _do_login(self):
        username = self._user_var.get().strip()
        password = self._pw_var.get()

        if not username or not password:
            self._login_err.set('Preenche utilizador e password.')
            return

        account = _check_credentials(username, password)
        if account is None:
            self._login_err.set('Credenciais incorrectas.')
            self._pw_var.set('')
            return

        self.username = account['display']
        self.role     = account['role']

        certs_dir = 'certs'
        parceiro  = 'bob' if self.role == 'alice' else 'alice'
        missing   = [f for f in [f'{self.role}.key',
                                  f'{self.role}.crt',
                                  f'{parceiro}.crt']
                     if not os.path.exists(os.path.join(certs_dir, f))]
        if missing:
            self._login_err.set(
                f'Certificados TLS em falta: {", ".join(missing)}\n'
                f'Execute: python gerar_certificados.py {self.role}')
            return

        self._login_err.set('')
        self.root.unbind('<Return>')
        self._main_screen()


    def _main_screen(self):
        for w in self.root.winfo_children():
            w.destroy()

        is_alice   = (self.role == 'alice')
        role_color = ACCENT if is_alice else '#7EB8F7'
        role_label = 'ALICE  -  Servidor QKD' if is_alice else 'BOB  -  Cliente QKD'

        self.root.geometry('1090x840')
        self.root.resizable(True, True)
        self.root.title(f'QKD Crypto Transfer  |  {self.username}  |  TLS 1.3')

        hdr = tk.Frame(self.root, bg=BG_PANEL, height=56)
        hdr.pack(fill=tk.X)
        hdr.pack_propagate(False)

        tk.Label(hdr, text=role_label, font=(F_UI, 13, 'bold'),
                 bg=BG_PANEL, fg=C_PRI).pack(side=tk.LEFT, padx=20, pady=14)

        hw_badge = 'MOCK' if not HAS_HARDWARE else 'RIGOL + TimeTagger'
        for txt, col in [(f'  {self.username}  ', role_color),
                         ('TLS 1.3', C_OK),
                         (hw_badge, '#E8A020')]:
            b = tk.Frame(hdr, bg=col if col in (role_color,) else BG_CARD,
                         padx=8, pady=4)
            b.pack(side=tk.LEFT, padx=4, pady=14)
            tk.Label(b, text=txt, font=(F_MONO, 8, 'bold'),
                     bg=b['bg'], fg='white').pack()

        self._tls_info_var = tk.StringVar(value='Sem ligacao')
        tk.Label(hdr, textvariable=self._tls_info_var,
                 font=(F_MONO, 8), bg=BG_PANEL, fg=C_SEC).pack(
            side=tk.LEFT, padx=12)

        mkbtn(hdr, 'Sair', self._logout, bg=BG_IN, w=6).pack(
            side=tk.RIGHT, padx=10, pady=10)

        main = tk.Frame(self.root, bg=BG)
        main.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)
        left  = tk.Frame(main, bg=BG)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 4))
        right = tk.Frame(main, bg=BG)
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(4, 0))

        net = mklf(left, ' Ligacao TLS ')
        net.pack(fill=tk.X, pady=3)
        r = tk.Frame(net, bg=BG_CARD)
        r.pack(fill=tk.X, padx=8, pady=4)

        if is_alice:
            mklbl(r, 'Porta:').pack(side=tk.LEFT)
            self._port_var = tk.StringVar(value='9999')
            tk.Entry(r, textvariable=self._port_var, width=7,
                     bg=BG_IN, fg=C_PRI, bd=0,
                     font=(F_MONO, 9)).pack(side=tk.LEFT, padx=4)
            mkbtn(r, 'Abrir Servidor', self._connect).pack(side=tk.LEFT, padx=6)
        else:
            mklbl(r, 'IP Alice:').pack(side=tk.LEFT)
            self._ip_var   = tk.StringVar(value='')
            self._port_var = tk.StringVar(value='9999')
            tk.Entry(r, textvariable=self._ip_var, width=15,
                     bg=BG_IN, fg=C_PRI, bd=0,
                     font=(F_MONO, 9)).pack(side=tk.LEFT, padx=3)
            mklbl(r, '  Porta:').pack(side=tk.LEFT)
            tk.Entry(r, textvariable=self._port_var, width=6,
                     bg=BG_IN, fg=C_PRI, bd=0,
                     font=(F_MONO, 9)).pack(side=tk.LEFT, padx=3)
            mkbtn(r, 'Ligar a Alice', self._connect).pack(side=tk.LEFT, padx=6)

        self._status_lbl = tk.Label(r, text='Desconectado',
                                    fg=C_ERR, bg=BG_CARD,
                                    font=(F_UI, 9, 'bold'))
        self._status_lbl.pack(side=tk.LEFT, padx=8)

        kb = mklf(left, f' Banco de Chaves QKD  (max {MAX_KEYS}) ')
        kb.pack(fill=tk.X, pady=3)
        self._grid = KeyGrid(kb)
        self._grid.pack(pady=3)

        ir = tk.Frame(kb, bg=BG_CARD)
        ir.pack(fill=tk.X, padx=8, pady=1)
        self._cnt_v  = tk.StringVar(value=f'0 / {MAX_KEYS} chaves')
        self._qber_v = tk.StringVar(value='QBER: --')
        tk.Label(ir, textvariable=self._cnt_v, bg=BG_CARD,
                 fg=ACCENT, font=(F_UI, 9, 'bold')).pack(side=tk.LEFT)
        tk.Label(ir, textvariable=self._qber_v, bg=BG_CARD,
                 fg=C_SEC, font=(F_UI, 9)).pack(side=tk.LEFT, padx=12)

        br = tk.Frame(kb, bg=BG_CARD)
        br.pack(fill=tk.X, padx=8, pady=3)

        if is_alice:
            self._gen_btn = mkbtn(br, f'Gerar Chaves ({MAX_KEYS})',
                                  self._start_gen, w=22)
            self._gen_btn.pack(side=tk.LEFT, padx=3)
            self._stp_btn = mkbtn(br, 'Parar', self._stop_gen, bg=C_ERR, w=7)
            self._stp_btn.configure(state=tk.DISABLED)
            self._stp_btn.pack(side=tk.LEFT, padx=3)

        mkbtn(br, 'Plot QBER', self._plot_qber,
              bg=BG_PANEL, w=10).pack(side=tk.LEFT, padx=3)
        mkbtn(br, 'Limpar', self._clear_bank,
              bg=BG_IN, w=7).pack(side=tk.LEFT, padx=3)

        pr = tk.Frame(kb, bg=BG_CARD)
        pr.pack(fill=tk.X, padx=8, pady=2)
        mklbl(pr, 'Progresso:').pack(side=tk.LEFT)
        self._prog = ttk.Progressbar(pr, length=340,
                                     maximum=MAX_KEYS, mode='determinate')
        self._prog.pack(side=tk.LEFT, padx=5)
        self._phase_v = tk.StringVar(value='')
        tk.Label(pr, textvariable=self._phase_v, bg=BG_CARD,
                 fg=C_WARN, font=(F_MONO, 8)).pack(side=tk.LEFT, padx=3)

        fx = mklf(right, ' Transferencia de Ficheiros (AES-256-GCM + SHA-256) ')
        fx.pack(fill=tk.X, pady=3)
        r2 = tk.Frame(fx, bg=BG_CARD)
        r2.pack(fill=tk.X, padx=8, pady=4)
        self._file_v = tk.StringVar()
        tk.Entry(r2, textvariable=self._file_v, width=40,
                 bg=BG_IN, fg=C_PRI, bd=0).pack(side=tk.LEFT, padx=3)
        mkbtn(r2, '...', self._pick_file, bg=BG_IN, w=3).pack(side=tk.LEFT)
        mkbtn(r2, 'ENVIAR', self._send_file).pack(side=tk.LEFT, padx=6)

        pr2 = tk.Frame(fx, bg=BG_CARD)
        pr2.pack(fill=tk.X, padx=8, pady=2)
        self._tx_v = tk.StringVar(value='')
        tk.Label(pr2, textvariable=self._tx_v, bg=BG_CARD,
                 fg=C_WARN, font=(F_MONO, 8)).pack(side=tk.LEFT)
        self._tx_bar = ttk.Progressbar(pr2, length=260,
                                        maximum=100, mode='determinate')
        self._tx_bar.pack(side=tk.LEFT, padx=5)

        r3 = tk.Frame(fx, bg=BG_CARD)
        r3.pack(fill=tk.X, padx=8, pady=2)
        mklbl(r3, 'Recepcao:').pack(side=tk.LEFT)
        self._recv_v = tk.StringVar(value=os.getcwd())
        tk.Entry(r3, textvariable=self._recv_v, width=36,
                 bg=BG_IN, fg=C_PRI, bd=0).pack(side=tk.LEFT, padx=3)
        mkbtn(r3, '...', lambda: self._recv_v.set(
            filedialog.askdirectory() or self._recv_v.get()),
              bg=BG_IN, w=3).pack(side=tk.LEFT)

        ll = mklf(right, ' Log ')
        ll.pack(fill=tk.BOTH, expand=True, pady=3)
        self._log_main = LogBox(ll, height=14)
        self._log_main.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        dl = mklf(right, ' Ultima Chave ')
        dl.pack(fill=tk.X, pady=3)
        self._detail_v = tk.StringVar(value='Nenhuma chave ainda.')
        tk.Label(dl, textvariable=self._detail_v, bg=BG_CARD,
                 fg=C_SEC, font=(F_MONO, 7),
                 wraplength=470, justify='left').pack(padx=6, pady=3)

        self._file_recv_dir_fn = lambda: self._recv_v.get()

    def _logout(self):
        if self.channel:
            try: self.channel.stop()
            except Exception: pass
        self.channel = None; self.connected = False
        self.role = None; self.username = None
        self._bank.clear(); self._bank_idx = 0
        self._qber_hist.clear()
        self.root.geometry('440x540')
        self.root.resizable(False, False)
        self._login_screen()


    def _connect(self):
        is_alice = (self.role == 'alice')
        port = int(self._port_var.get())
        host = '0.0.0.0' if is_alice else self._ip_var.get().strip()

        if not is_alice and not host:
            messagebox.showerror('Erro', 'Insere o IP de Alice.')
            return

        self.channel = QKDChannel(host, port, server=is_alice, role=self.role)
        self._register_handlers()

        def thr():
            try:
                status = 'Aguardar Bob...' if is_alice else f'A ligar {host}...'
                self._ui(self._status_lbl.configure, text=status, fg=C_WARN)
                self.channel.start()
                self.connected = True
                tls = self.channel.get_tls_info()
                self._ui(self._status_lbl.configure, text='Ligado!', fg=C_OK)
                self._ui(self._tls_info_var.set,
                         f'{tls["versao"]}  |  {tls["cifra"]}  |  Peer: {tls["peer_cn"]}')
                self._log('Canal TLS estabelecido.', 'ok')
                self._log(f'TLS: {tls["versao"]}  Cifra: {tls["cifra"]}  '
                          f'Peer: {tls["peer_cn"]}', 'tls')
            except FileNotFoundError as e:
                self._ui(self._status_lbl.configure, text='Sem certificado!', fg=C_ERR)
                self._log(str(e), 'err')
            except ssl.SSLError as e:
                self._ui(self._status_lbl.configure, text='Erro TLS!', fg=C_ERR)
                self._log(f'TLS rejeitado: {e}', 'err')
            except Exception as e:
                self._ui(self._status_lbl.configure, text='Erro!', fg=C_ERR)
                self._log(f'Erro: {e}', 'err')

        threading.Thread(target=thr, daemon=True).start()

    def _register_handlers(self):
        self.channel.register_handler(MSG_FILE_HEADER, self._on_file_header)
        self.channel.register_handler(MSG_FILE_CHUNK,  self._on_file_chunk)
        self.channel.register_handler(MSG_FILE_END,    self._on_file_end)
        self.channel.register_handler(MSG_FILE_ACK,    self._on_file_ack)
        if self.role == 'alice':
            self.channel.register_handler(MSG_KEYGEN_SIFT,   self._a_on_sift)
            self.channel.register_handler(MSG_KEYGEN_QBER,   self._a_on_qber)
            self.channel.register_handler(MSG_KEYGEN_VERIFY, self._a_on_verify)
            self.channel.register_handler(MSG_KEYGEN_KEY_OK, self._a_on_keyok)
            self._alice_cas = AliceCascadeServer(
                self.channel, log_fn=lambda m: self._log(m, 'info'))
        else:
            self.channel.register_handler(MSG_KEYGEN_START,     self._b_on_start)
            self.channel.register_handler(MSG_KEYGEN_ROUND,     self._b_on_round)
            self.channel.register_handler(MSG_KEYGEN_BOB_READY, self._b_on_ready)
            self.channel.register_handler(MSG_KEYGEN_QBER,      self._b_on_qber)
            self.channel.register_handler(MSG_KEYGEN_VERIFY,    self._b_on_verify)
            self.channel.register_handler(MSG_KEYGEN_DONE,      self._b_on_done)
            self._bob_cas_ch = TcpCascadeChannel(self.channel)
            self.channel.register_handler(
                MSG_CASCADE_PARITY_RESP,
                lambda ch, mt, d: self._bob_cas_ch.handle_parity_response(d))


    def _start_gen(self):
        if not self.connected:
            messagebox.showerror('Erro', 'Sem ligacao TLS.')
            return
        if self._keygen_active:
            return
        self._keygen_active = True
        self._stop_ev.clear()
        self._ui(self._gen_btn.configure, state=tk.DISABLED)
        self._ui(self._stp_btn.configure, state=tk.NORMAL)
        threading.Thread(target=self._alice_loop, daemon=True).start()

    def _stop_gen(self):
        self._stop_ev.set()

    def _alice_loop(self):
        count = self._grid.count()
        self.channel.send(MSG_KEYGEN_START,
                          json.dumps({'target': MAX_KEYS}).encode())
        mode_label = 'MOCK' if not HAS_HARDWARE else 'RIGOL HW'
        self._log(f'Inicio de geracao: {MAX_KEYS} chaves [{mode_label}].', 'hw')

        if HAS_HARDWARE:
            try:
                from Alice_Control.awgRIGOL import awg_RIGOL
                self._sv('_phase_v', 'Configurar RIGOL...')
                self._log('A configurar RIGOL/AWG...', 'hw')
                awg_RIGOL()
                self._log('RIGOL configurado e sequencia iniciada.', 'hw')
            except Exception as e:
                self._log(f'ERRO RIGOL/AWG: {e}', 'err')
                try:
                    self.channel.send(MSG_KEYGEN_DONE,
                                      json.dumps({'total': count}).encode())
                except Exception:
                    pass
                messagebox.showerror('Erro Hardware',
                                     f'Falha ao configurar RIGOL/AWG:\n{e}')
                self._keygen_active = False
                self._ui(self._gen_btn.configure, state=tk.NORMAL)
                self._ui(self._stp_btn.configure, state=tk.DISABLED)
                return

        rnd = 0
        while count < MAX_KEYS and not self._stop_ev.is_set():
            rnd  += 1
            slot  = count

            self._sv('_phase_v', f'R{rnd}: generate_set()...')

            try:
                hw_set  = alice_generate_key_set(rnd, bit_count=RAW_SIZE)
                raw_a   = hw_set['key']
                bases_a = hw_set['base']
                decoy   = hw_set['decoy']
                self._log(
                    f'R{rnd}: generate_set() OK - {len(raw_a)} bits '
                    f'(alvo: {TARGET_SIFTED_BITS} sifted / '
                    f'{TARGET_BOB_DETECTIONS} detecoes Bob)', 'hw')
            except Exception as e:
                self._log(f'R{rnd}: ERRO generate_set: {e}', 'err')
                messagebox.showerror('Erro Hardware',
                                     f'generate_set falhou na ronda {rnd}:\n{e}')
                break

            self._alice_raw_a   = raw_a
            self._alice_bases_a = bases_a
            self._alice_decoy   = decoy

            qber_seed = int.from_bytes(os.urandom(4), 'big') & 0x7FFFFFFF

            self._log(f'--- R{rnd} ---', 'info')

            self._sift_ev.clear()

            pkt = {
                'round':     rnd,
                'slot':      slot,
                'qber_seed': qber_seed,
            }
            self.channel.send(MSG_KEYGEN_ROUND, json.dumps(pkt).encode())
            self._sv('_phase_v', f'R{rnd}: aguardar indices Bob...')

            if not self._sift_ev.wait(timeout=120):
                self._log(f'Timeout R{rnd} - Bob nao respondeu.', 'err')
                break

            sd = self._sift_data or {}
            if sd.get('abort'):
                self._log(f'R{rnd}: Bob abortou antes do sifting.', 'warn')
                continue
            block_qber = sd.get('qber_estimate')
            if block_qber is not None:
                self._sv('_qber_v', f'QBER: {block_qber*100:.2f}%')
                self._log(
                    f'R{rnd}: QBER bloco completo={block_qber*100:.2f}% '
                    f'({sd.get("qber_errors", 0)}/'
                    f'{sd.get("qber_compared", 0)})',
                    'warn' if block_qber >= MAX_QBER else 'ok')
            valid_indices = sd.get('valid_indices', [])
            bases_b       = sd.get('bases_b', '')
            if len(bases_b) != len(valid_indices):
                self._log(f'R{rnd}: bases_b ({len(bases_b)}) != indices ({len(valid_indices)}).', 'err')
                self.channel.send(MSG_KEYGEN_BOB_READY,
                                  json.dumps({'abort': True,
                                              'bases_a_sifted': '',
                                              'decoy_sifted': ''}).encode())
                continue

            self._sv('_phase_v', f'R{rnd}: sifting sincronizado...')
            try:
                sifted_data    = alice_sift_synchronized(raw_a, bases_a, decoy, valid_indices)
                alice_sifted   = sifted_data['raw_a_sifted']
                bases_a_sifted = sifted_data['bases_a_sifted']
                decoy_sifted   = sifted_data['decoy_sifted']
            except Exception as e:
                self._log(f'R{rnd}: Erro sifting sincronizado: {e}', 'err')
                self.channel.send(MSG_KEYGEN_BOB_READY,
                                  json.dumps({'abort': True,
                                              'bases_a_sifted': '',
                                              'decoy_sifted': ''}).encode())
                continue

            alice_key_material = _filter_signal_base_match(
                alice_sifted, bases_a_sifted, bases_b, decoy_sifted)

            signal_count = sum(bit == '1' for bit in decoy_sifted)
            base_match_count = sum(
                a == b for a, b in zip(bases_a_sifted, bases_b)
            )
            self._log(
                f'R{rnd}: debug sifting Alice | '
                f'recebidos={len(valid_indices)} '
                f'signal={signal_count} '
                f'base_match={base_match_count} '
                f'signal+base_match={len(alice_key_material)}',
                'info')

            if len(alice_key_material) < POST_SIFT_MIN_BITS:
                self._log(f'R{rnd}: sifted insuficiente ({len(alice_key_material)} bits apos bases/decoy).', 'warn')
                self.channel.send(MSG_KEYGEN_BOB_READY,
                                  json.dumps({'abort': True,
                                              'bases_a_sifted': '',
                                              'decoy_sifted': ''}).encode())
                continue

            self._alice_key_material = alice_key_material
            self._alice_round = rnd
            self._alice_round_qber = None
            self._log(
                f'Alice: detecoes={len(alice_sifted)} '
                f'matched={len(alice_key_material)} bits antes da amostra QBER',
                'info')

            self._keyok_ev.clear()
            self._keyok_data = {}

            self.channel.send(MSG_KEYGEN_BOB_READY,
                              json.dumps({'abort': False,
                                          'bases_a_sifted': bases_a_sifted,
                                          'decoy_sifted':   decoy_sifted}).encode())
            self._sv('_phase_v', f'R{rnd}: Cascade...')

            if not self._keyok_ev.wait(timeout=300):
                self._log(f'Timeout Cascade R{rnd}.', 'err')
                break

            if not self._keyok_data.get('ok', False):
                self._log(
                    f'R{rnd}: Bob rejeitou a ronda: '
                    f'{self._keyok_data.get("error", "erro desconhecido")}',
                    'warn')
                continue

            alice_secret = self._alice_cas.get_secret_key_bits()
            if not alice_secret:
                self._log('PA nao completou.', 'err')
                continue

            qber_est = (
                self._alice_block_qber
                if self._alice_block_qber is not None
                else (self._alice_round_qber or 0.0)
            )

            self._bank.append(alice_secret)
            count += 1
            self._qber_hist.append((rnd, qber_est))

            self._ui(self._grid.add_key, slot, alice_secret, True)
            self._sv('_cnt_v',  f'{count} / {MAX_KEYS} chaves')
            self._sv('_qber_v', f'QBER: {qber_est*100:.2f}%')
            self._ui(self._prog.configure, value=count)
            self._sv('_detail_v',
                     f'R{rnd} | {len(alice_secret)} bits | '
                     f'QBER={qber_est*100:.2f}%\n{alice_secret[:72]}...')
            self._log(f'Chave {count} guardada.', 'ok')

        self.channel.send(MSG_KEYGEN_DONE, json.dumps({'total': count}).encode())
        self._keygen_active = False
        self._ui(self._gen_btn.configure, state=tk.NORMAL)
        self._ui(self._stp_btn.configure, state=tk.DISABLED)
        self._sv('_phase_v', 'Concluido')
        self._log(f'Geracao completa: {count} chaves.', 'ok')

    def _a_on_sift(self, ch, mt, data):
        self._sift_data = json.loads(data.decode())
        qber_errors = int(self._sift_data.get('qber_errors', 0))
        qber_compared = int(self._sift_data.get('qber_compared', 0))
        self._alice_block_qber = (
            qber_errors / qber_compared if qber_compared else None
        )
        self._sift_data['qber_estimate'] = self._alice_block_qber
        self._sift_ev.set()

    def _a_on_qber(self, ch, mt, data):
        obj = json.loads(data.decode())
        rnd = obj.get('round')
        indices = [int(i) for i in obj.get('sample_indices', [])]
        bob_sample = obj.get('sample_bits', '')
        material = self._alice_key_material or ''

        error = None
        if rnd != self._alice_round:
            error = f'ronda QBER inesperada: {rnd}'
        elif len(indices) != len(bob_sample):
            error = 'amostra QBER com tamanhos inconsistentes'
        elif len(set(indices)) != len(indices):
            error = 'amostra QBER contem indices repetidos'
        elif any(index < 0 or index >= len(material) for index in indices):
            error = 'amostra QBER contem indices fora da chave'

        if error:
            self.channel.send(
                MSG_KEYGEN_QBER,
                json.dumps({'round': rnd, 'abort': True, 'error': error}).encode())
            return

        alice_sample = ''.join(material[index] for index in indices)
        errors = sum(a != b for a, b in zip(alice_sample, bob_sample))
        qber = errors / len(indices) if indices else 1.0
        sample_set = set(indices)
        alice_key_bits = ''.join(
            bit for index, bit in enumerate(material)
            if index not in sample_set
        )

        self._alice_cas.set_alice_key(Key(alice_key_bits))
        self._alice_round_qber = qber
        self.channel.send(
            MSG_KEYGEN_QBER,
            json.dumps({
                'round': rnd,
                'abort': qber >= MAX_QBER,
                'qber': qber,
                'errors': errors,
                'sample_size': len(indices),
                'remaining_bits': len(alice_key_bits),
                'error': 'QBER acima do limite' if qber >= MAX_QBER else '',
            }).encode())

    def _a_on_verify(self, ch, mt, data):
        obj = json.loads(data.decode())
        rnd = obj.get('round')
        alice_bits = self._alice_cas.get_reconciled_key_bits() or ''
        alice_digest = hashlib.sha256(alice_bits.encode('ascii')).hexdigest()
        ok = rnd == self._alice_round and hmac.compare_digest(
            alice_digest, obj.get('digest', ''))
        self._log(
            f'R{rnd}: debug verificacao | '
            f'alice_bits={len(alice_bits)} '
            f'alice_sha256={alice_digest[:16]} '
            f'bob_sha256={obj.get("digest", "")[:16]}',
            'info')
        self._log(
            f'R{rnd}: verificacao pos-Cascade '
            f'{"OK" if ok else "FALHOU"}.',
            'ok' if ok else 'err')
        self.channel.send(
            MSG_KEYGEN_VERIFY,
            json.dumps({'round': rnd, 'ok': ok}).encode())

    def _a_on_keyok(self, ch, mt, data):
        self._keyok_data = json.loads(data.decode())
        self._keyok_ev.set()


    def _b_on_start(self, ch, mt, data):
        obj = json.loads(data.decode())
        self._log(f'Geracao iniciada (alvo={obj["target"]}).', 'info')
        self._ui(self._grid.clear)
        self._bank.clear()
        self._bank_idx = 0

        if self._bob_wf is not None:
            try:
                self._bob_wf.stop()
            except Exception:
                pass
        self._bob_wf = BobWorkflow(log_fn=lambda m: self._log(m, 'info'))
        self._bob_wf.start_acquisition_and_analysis()
        self._log('BobWorkflow iniciado (mock/hardware).', 'hw')

    def _b_on_round(self, ch, mt, data):
        threading.Thread(target=self._bob_round,
                         args=(json.loads(data.decode()),),
                         daemon=True).start()

    def _b_on_ready(self, ch, mt, data):
        self._ready_data = json.loads(data.decode())
        self._ready_ev.set()

    def _b_on_qber(self, ch, mt, data):
        self._qber_data = json.loads(data.decode())
        self._qber_ev.set()

    def _b_on_verify(self, ch, mt, data):
        self._verify_data = json.loads(data.decode())
        self._verify_ev.set()

    def _b_on_done(self, ch, mt, data):
        obj = json.loads(data.decode())
        self._log(f'Geracao concluida: {obj["total"]} chaves.', 'ok')
        self._sv('_phase_v', 'Concluido')

    def _bob_round(self, pkt):
        rnd     = pkt['round']
        slot    = pkt['slot']
        qseed   = pkt['qber_seed']

        self._log(f'--- R{rnd} ---', 'info')
        self._sv('_phase_v', f'R{rnd}: analise TimeTagger...')

        if self._bob_wf is None:
            self._log(f'R{rnd}: BobWorkflow nao iniciado.', 'err')
            self.channel.send(MSG_KEYGEN_SIFT,
                              json.dumps({'abort': True, 'valid_indices': [],
                                          'bases_b': ''}).encode())
            return

        self._bob_wf.set_alice_data()
        analysis_result = self._bob_wf.wait_for_analysis(timeout=60)

        if analysis_result is None:
            self._log(f'R{rnd}: Timeout analise TimeTagger.', 'err')
            self.channel.send(MSG_KEYGEN_SIFT,
                              json.dumps({'abort': True, 'valid_indices': [],
                                          'bases_b': ''}).encode())
            return

        valid_indices = analysis_result['valid_indices']
        bob_sifted    = analysis_result['sifted_key']
        bases_b       = analysis_result['bases_b']
        block_qber    = analysis_result.get('qber_estimate')
        block_errors  = analysis_result.get('qber_errors', 0)
        block_compared = analysis_result.get('qber_compared', 0)
        self._log(f'R{rnd}: {len(bob_sifted)} bits sifted', 'hw')
        if block_qber is not None:
            self._sv('_qber_v', f'QBER: {block_qber*100:.2f}%')
            self._log(
                f'R{rnd}: QBER bloco completo={block_qber*100:.2f}% '
                f'({block_errors}/{block_compared})',
                'warn' if block_qber >= MAX_QBER else 'ok')

        self._ready_ev.clear()

        self.channel.send(MSG_KEYGEN_SIFT,
                          json.dumps({
                              'valid_indices': valid_indices,
                              'bases_b':       bases_b,
                              'qber_estimate': block_qber,
                              'qber_errors': block_errors,
                              'qber_compared': block_compared,
                          }).encode())
        self._sv('_phase_v', f'R{rnd}: aguardar Alice...')

        if not self._ready_ev.wait(timeout=60):
            self._log(f'Timeout Alice R{rnd}.', 'err')
            self._bob_wf.reset_round()
            return
        if self._ready_data.get('abort'):
            self._log(f'R{rnd} abortada por Alice (sifted insuficiente).', 'warn')
            self._bob_wf.reset_round()
            return

        self._bob_wf.receive_alice_sifted_data({
            'bases_a_sifted': self._ready_data.get('bases_a_sifted', ''),
            'decoy_sifted':   self._ready_data.get('decoy_sifted', ''),
        })

        cascade_input = self._bob_wf.get_cascade_input()
        if cascade_input is None:
            self._log(f'R{rnd}: Dados incompletos para Cascade.', 'err')
            self.channel.send(
                MSG_KEYGEN_KEY_OK,
                json.dumps({'round': rnd, 'slot': slot, 'ok': False,
                            'error': 'dados incompletos para Cascade'}).encode())
            self._bob_wf.reset_round()
            return

        self._log(
            f'R{rnd}: debug cascade input Bob | '
            f'detecoes_recebidas={len(bob_sifted)} '
            f'indices_recebidos={len(valid_indices)} '
            f'apos_signal+bases={len(cascade_input["sifted_key"])} '
            f'indices_repetidos={len(valid_indices) - len(set(valid_indices))}',
            'info')

        bob_material = cascade_input['sifted_key']
        _, bob_key_bits, sample_indices = estimate_qber_from_sample(
            bob_material, bob_material, QBER_SAMPLE_RATIO, qseed)
        sample_bits = ''.join(bob_material[index] for index in sample_indices)
        sample_digest = hashlib.sha256(
            sample_bits.encode('ascii')).hexdigest()[:16]
        self._log(
            f'R{rnd}: debug amostra QBER Bob | material={len(bob_material)} '
            f'ratio={QBER_SAMPLE_RATIO:.2f} amostra={len(sample_indices)} '
            f'restantes={len(bob_key_bits)} '
            f'indices[:12]={sample_indices[:12]} '
            f'sample_sha256={sample_digest}',
            'info')

        self._qber_ev.clear()
        self._qber_data = {}
        self.channel.send(
            MSG_KEYGEN_QBER,
            json.dumps({
                'round': rnd,
                'sample_indices': sample_indices,
                'sample_bits': sample_bits,
            }).encode())

        if not self._qber_ev.wait(timeout=60):
            self._log(f'R{rnd}: Timeout na estimativa QBER.', 'err')
            self.channel.send(
                MSG_KEYGEN_KEY_OK,
                json.dumps({'round': rnd, 'slot': slot, 'ok': False,
                            'error': 'timeout QBER'}).encode())
            self._bob_wf.reset_round()
            return

        qber_data = self._qber_data
        if qber_data.get('round') != rnd or qber_data.get('abort'):
            error = qber_data.get('error', 'estimativa QBER rejeitada')
            self._log(f'R{rnd}: {error}.', 'warn')
            self.channel.send(
                MSG_KEYGEN_KEY_OK,
                json.dumps({'round': rnd, 'slot': slot, 'ok': False,
                            'error': error}).encode())
            self._bob_wf.reset_round()
            return

        qber_est = float(qber_data['qber'])
        self._log(
            f'R{rnd}: debug QBER Bob | '
            f'erros={qber_data.get("errors")} '
            f'amostra={qber_data.get("sample_size")} '
            f'qber={qber_est:.6f} limite={MAX_QBER:.6f} '
            f'restantes_Alice={qber_data.get("remaining_bits")} '
            f'restantes_Bob={len(bob_key_bits)}',
            'info')

        self._log(
            f'R{rnd}: {len(bob_sifted)} bits sifted | '
            f'{len(valid_indices)} indices | QBER amostra {qber_est*100:.2f}% '
            f'({qber_data.get("errors")}/{qber_data.get("sample_size")}) | '
            f'a iniciar Cascade...', 'ok'
        )

        self._sv('_phase_v', f'R{rnd}: Cascade...')
        self._log(f'Bob key bits: {len(bob_key_bits)}', 'info')

        try:
            reconciled, stats = run_cascade_bob(
                Key(bob_key_bits), max(qber_est, 0.01),
                self._bob_cas_ch,
                log_fn=lambda m: self._log(m, 'info'))
            self._log(f'Cascade OK | msgs={stats.ask_parity_messages} '
                      f't={stats.elapsed_real_time:.2f}s', 'ok')
        except Exception as e:
            self._log(f'Cascade ERRO: {e}', 'err')
            self.channel.send(
                MSG_KEYGEN_KEY_OK,
                json.dumps({'round': rnd, 'slot': slot, 'ok': False,
                            'error': f'Cascade: {e}'}).encode())
            self._bob_wf.reset_round()
            return
        reconciled_str = str(reconciled)

        self._verify_ev.clear()
        self._verify_data = {}
        reconciled_digest = hashlib.sha256(
            reconciled_str.encode('ascii')).hexdigest()
        self._log(
            f'R{rnd}: debug pos-Cascade Bob | '
            f'bits={len(reconciled_str)} '
            f'sha256={reconciled_digest[:16]}',
            'info')
        self.channel.send(
            MSG_KEYGEN_VERIFY,
            json.dumps({'round': rnd, 'digest': reconciled_digest}).encode())

        if not self._verify_ev.wait(timeout=60):
            self._log(f'R{rnd}: Timeout verificacao pos-Cascade.', 'err')
            self.channel.send(
                MSG_KEYGEN_KEY_OK,
                json.dumps({'round': rnd, 'slot': slot, 'ok': False,
                            'error': 'timeout verificacao pos-Cascade'}).encode())
            self._bob_wf.reset_round()
            return

        if (self._verify_data.get('round') != rnd or
                not self._verify_data.get('ok', False)):
            self._log(f'R{rnd}: Chaves diferentes apos Cascade.', 'err')
            self.channel.send(
                MSG_KEYGEN_KEY_OK,
                json.dumps({'round': rnd, 'slot': slot, 'ok': False,
                            'error': 'chaves diferentes apos Cascade'}).encode())
            self._bob_wf.reset_round()
            return

        self._log(f'R{rnd}: Chaves reconciliadas confirmadas.', 'ok')

        self._sv('_phase_v', f'R{rnd}: Privacy Amplification...')
        pa = choose_pa_algorithm()
        self._bob_cas_ch.start_privacy_amplification()
        self._bob_cas_ch.run_privacy_amplification(pa)
        self._bob_cas_ch.end_privacy_amplification()
        time.sleep(0.05)

        bob_secret = apply_privacy_amplification(reconciled_str, pa)
        self._log(f'PA ({pa}): {len(bob_secret)} bits.', 'ok')

        self._bank.append(bob_secret)
        count = len(self._bank)
        display_qber = block_qber if block_qber is not None else qber_est
        self._qber_hist.append((rnd, display_qber))

        self._ui(self._grid.add_key, slot, bob_secret, True)
        self._sv('_cnt_v',  f'{count} / {MAX_KEYS} chaves')
        self._sv('_qber_v', f'QBER: {display_qber*100:.2f}%')
        self._ui(self._prog.configure, value=count)
        self._sv('_detail_v',
                 f'R{rnd} | {len(bob_secret)} bits | '
                 f'QBER={display_qber*100:.2f}%\n{bob_secret[:72]}...')
        self._log(f'Chave {count} guardada.', 'ok')

        self.channel.send(MSG_KEYGEN_KEY_OK,
                          json.dumps({'round': rnd, 'slot': slot,
                                      'ok': True, 'error': ''}).encode())

        self._bob_wf.reset_round()


    def _clear_bank(self):
        self._bank.clear(); self._bank_idx = 0
        self._ui(self._grid.clear)
        self._sv('_cnt_v', f'0 / {MAX_KEYS} chaves')
        self._ui(self._prog.configure, value=0)
        self._qber_hist.clear()

    def _pop_key(self):
        if self._bank_idx < len(self._bank):
            bits = self._bank[self._bank_idx]
            self._bank_idx += 1
            return bits
        return None


    def _plot_qber(self):
        if not self._qber_hist:
            messagebox.showinfo('Sem dados', 'Gere chaves primeiro.')
            return
        QBERWindow(self.root, self._qber_hist, [])


    def _pick_file(self):
        f = filedialog.askopenfilename(
            filetypes=[('Todos os ficheiros', '*.*'),
                       ('Texto',  '*.txt'),
                       ('PDF',    '*.pdf'),
                       ('Audio',  '*.mp3 *.wav *.flac'),
                       ('Video',  '*.mp4 *.mkv *.avi')])
        if f:
            self._file_v.set(f)

    def _send_file(self):
        if not self.connected:
            messagebox.showerror('Erro', 'Sem ligacao TLS.')
            return
        threading.Thread(target=self._send_file_thread, daemon=True).start()

    def _send_file_thread(self):
        if not HAS_CRYPTO:
            self._log('pip install cryptography', 'err')
            return
        path = self._file_v.get()
        if not path or not os.path.exists(path):
            self._log('Ficheiro invalido.', 'err')
            return
        key_bits = self._pop_key()
        if not key_bits:
            self._log('Banco de chaves vazio!', 'err')
            messagebox.showerror('Sem chaves', 'Banco de chaves vazio.')
            return

        aes_key    = _bits_to_key(key_bits)
        aes        = AESGCM(aes_key)
        filesize   = os.path.getsize(path)
        filename   = os.path.basename(path)
        num_chunks = max(1, math.ceil(filesize / CHUNK_SIZE))
        base_nonce = os.urandom(12)

        self._sv('_tx_v', 'SHA-256...')
        sha256_pt = _sha256_file(path)
        self._log(f'Envio: {filename} ({_fmt_size(filesize)}, {num_chunks} chunks)', 'info')

        meta = {'filename': filename, 'filesize': filesize,
                'sha256_plaintext': sha256_pt,
                'nonce_base_hex': base_nonce.hex(),
                'num_chunks': num_chunks, 'chunk_size': CHUNK_SIZE}
        self.channel.send(MSG_FILE_HEADER, json.dumps(meta).encode())

        t0 = time.perf_counter()
        with open(path, 'rb') as f:
            for idx in range(num_chunks):
                pt    = f.read(CHUNK_SIZE)
                nonce = _chunk_nonce(base_nonce, idx)
                ct    = aes.encrypt(nonce, pt, None)
                self.channel.send(MSG_FILE_CHUNK, idx.to_bytes(4, 'big') + ct)
                self._sv('_tx_v', f'Chunk {idx+1}/{num_chunks}')
                self._ui(self._tx_bar.configure,
                         value=int((idx+1)/num_chunks*100))

        self._file_ack_ev.clear()
        self.channel.send(MSG_FILE_END, json.dumps({'filename': filename}).encode())

        if self._file_ack_ev.wait(timeout=30):
            ack = self._file_ack_data
            elapsed = time.perf_counter() - t0
            speed   = filesize / elapsed / 1e6 if elapsed > 0 else 0
            if ack.get('ok'):
                self._log(f'Entregue: {ack.get("filename")} '
                          f'| {elapsed:.1f}s | {speed:.1f} MB/s', 'ok')
            else:
                self._log(f'ERRO receptor: {ack.get("error")}', 'err')
        else:
            self._log('Timeout confirmacao.', 'warn')

        self._sv('_tx_v', '')
        self._ui(self._tx_bar.configure, value=0)

    def _on_file_header(self, ch, mt, data):
        if not HAS_CRYPTO: return
        meta     = json.loads(data.decode())
        key_bits = self._pop_key()
        if not key_bits:
            self._log('Banco vazio - nao posso receber.', 'err')
            return
        self._file_recv.start(meta, _bits_to_key(key_bits))
        self._log(f'A receber: {meta["filename"]} '
                  f'({_fmt_size(meta["filesize"])}, {meta["num_chunks"]} chunks)', 'info')
        self._sv('_tx_v', f'Recebendo {meta["filename"]}...')
        self._ui(self._tx_bar.configure, value=0)

    def _on_file_chunk(self, ch, mt, data):
        if not self._file_recv.active: return
        self._file_recv.add_chunk(data)
        meta = self._file_recv._meta
        if meta:
            received = len(self._file_recv._chunks)
            total    = meta['num_chunks']
            self._ui(self._tx_bar.configure,
                     value=int(received/total*100) if total > 0 else 0)
            self._sv('_tx_v', f'Chunk {received}/{total}')

    def _on_file_end(self, ch, mt, data):
        recv_dir = self._file_recv_dir_fn()
        ok, result = self._file_recv.finish(recv_dir)
        if ok:
            self._log(f'Ficheiro recebido e verificado: {result}', 'ok')
            self._sv('_tx_v', f'OK: {result}')
            self._ui(self._tx_bar.configure, value=100)
            ack = {'ok': True, 'filename': result, 'error': ''}
        else:
            self._log(f'ERRO recepcao: {result}', 'err')
            self._sv('_tx_v', 'ERRO')
            ack = {'ok': False, 'filename': '', 'error': result}
        self.channel.send(MSG_FILE_ACK, json.dumps(ack).encode())

        def _clear():
            time.sleep(3)
            self._sv('_tx_v', '')
            self._ui(self._tx_bar.configure, value=0)
        threading.Thread(target=_clear, daemon=True).start()

    def _on_file_ack(self, ch, mt, data):
        self._file_ack_data = json.loads(data.decode())
        self._file_ack_ev.set()

if __name__ == '__main__':
    root = tk.Tk()
    App(root)
    root.mainloop()
