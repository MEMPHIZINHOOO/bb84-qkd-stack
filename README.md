# bb84-qkd-stack

**End to end BB84 Quantum Key Distribution over real optical hardware.**

A working, polarisation encoded BB84 Quantum Key Distribution (QKD) system that goes from real optical
hardware all the way to an encrypted file transfer. It covers the full chain: state generation on
Alice's side, single photon detection and time bin analysis on Bob's side, synchronised sifting, QBER
estimation, Cascade error reconciliation, privacy amplification, and finally secure use of the
distilled key over a TLS 1.3 channel with AES-256-GCM.

This work was carried out at **QuLab, the Quantum Optics Laboratory at Instituto Superior Técnico
(IST), Lisbon**, where I have been doing research since my first year at university. The optical
physics and much of the hardware come from ongoing laboratory research (see
[Authorship and acknowledgements](#authorship-and-acknowledgements)); my own contribution was mainly
the integration layer: the application, the authenticated classical channel, and the software that
turns the quantum optics into usable, encrypted key material.

> **Tech:** Python, tkinter (GUI), TLS 1.3 (mutual auth, EC P-384), AES-256-GCM, Swabian TimeTagger,
> RIGOL DG5000 AWG, SNSPD and SPAD single photon detectors.

![Optical setup seen from above](docs/figures/setup.jpeg)

*The optical table at QuLab: 1550 nm laser source, fibre polarisation controllers, polarisation
maintaining and single mode fibre, an FPGA/AWG driving the modulator, and the single photon detectors
feeding the time tagger.*

---

## What the system does

A practical QKD link is more than the optical experiment. It also needs reliable acquisition and
interpretation of detection events, an authenticated classical channel, error reconciliation, privacy
amplification, secure key management, and an application that can actually consume the key. This
project implements that whole pipeline:

1. **State preparation (Alice).** Weak coherent pulses at 1550 nm are polarisation modulated by a
   LiNbO3 phase modulator inside a Sagnac interferometer (the POGNAC scheme). The simplified BB84
   variant uses three states and one decoy level: the `Z` basis carries the key and the `X` basis is
   used for monitoring.
2. **Acquisition and time bin analysis (Bob).** A time multiplexed polarisation analyser encodes the
   measurement basis in the photon arrival time, using only two single photon detectors. Timestamps
   are read from a Swabian TimeTagger and classified into bases and bits.
3. **Synchronised sifting.** Bob sends the indices of his valid detections; Alice sifts her raw key
   against exactly those indices, so both sides keep the same positions.
4. **QBER estimation.** A random subset of the sifted key is compared over the public channel. If the
   QBER rises above the security threshold, the round is aborted.
5. **Error reconciliation (Cascade).** Bob runs the Cascade algorithm and exchanges block parities
   with Alice over TCP until the two sifted keys agree.
6. **Privacy amplification.** The reconciled key is compressed with a universal hash function (Bob
   picks one at random from a small family: SHA-256, SHA3-256, BLAKE2s, SHA-512, SHA3-512).
7. **Secure use of the key.** The distilled 256 bit key encrypts a file transfer with AES-256-GCM,
   over a TCP channel already protected by mutually authenticated TLS 1.3.

---

## The physics in brief

Qubits are encoded in the polarisation of weak coherent pulses. In the POGNAC modulator, the two
counter propagating paths of the Sagnac loop acquire a relative phase, so the state leaving the
interferometer is

$$|\psi_{\text{out}}\rangle = \tfrac{1}{\sqrt{2}}\left(\,|H\rangle + e^{\,i(\phi_1 - \phi_2)}\,|V\rangle\,\right).$$

By choosing the voltages applied to the modulator, this produces the four states used in the protocol,
forming two mutually unbiased bases:

$$|D\rangle = \tfrac{1}{\sqrt{2}}\left(|H\rangle + |V\rangle\right), \qquad
  |A\rangle = \tfrac{1}{\sqrt{2}}\left(|H\rangle - |V\rangle\right),$$

$$|R\rangle = \tfrac{1}{\sqrt{2}}\left(|H\rangle + i\,|V\rangle\right), \qquad
  |L\rangle = \tfrac{1}{\sqrt{2}}\left(|H\rangle - i\,|V\rangle\right).$$

Security comes from the quantum states themselves. By the no cloning theorem an unknown quantum state
cannot be copied, so an eavesdropper measuring the photons in transit necessarily disturbs them and
raises the error rate. That is why the quantum bit error rate is the quantity that decides whether a
round is trusted or thrown away.

During reconciliation, Cascade divides the sifted keys into blocks whose size is set from the error
rate $Q$ so that each block holds about one error on average:

$$N_1 = \left\lceil \frac{0.73}{Q} \right\rceil .$$

This appears directly in the code as `math.ceil(0.73 / ber)`, with the block size doubling on each
following pass. The number of bits disclosed during error correction, which privacy amplification must
later remove, is bounded by the Shannon leakage

$$\lambda_{\text{EC}} = f_{\text{EC}}\; n\; h(Q), \qquad
  h(x) = -x\log_2 x - (1-x)\log_2(1-x),$$

where $n$ is the sifted key length, $h$ is the binary entropy function, and $f_{\text{EC}}$ is the
reconciliation efficiency (close to 1 for an ideal protocol).

---

## Results

The numbers below come from the experimental campaign, measured over a deployed dark fibre link on the
IST Alameda campus connecting the Quantum Optics Laboratory (QuLab) to the Magnetic Optical Trap
Laboratory (MOTLab). The physical separation is about 700 m, but the channel runs five round trips
(around 7 km of fibre) with several midway connections, so its effective loss is comparable to roughly
a 200 km continuous fibre link.

![Campus optical link](docs/figures/fig41_campus_link.png)

Two detector types were compared on Bob's side: SPADs at about 10 percent detection efficiency and
SNSPDs at about 90 percent.

| Metric | SNSPD | SPAD |
|---|---|---|
| Maximum secret key rate | 6.454 kbit/s | 1.349 kbit/s |
| Minimum QBER (sifted `Z` bits, before correction) | 1.78 plus or minus 0.25 % | 2.02 plus or minus 0.28 % |
| State preparation fidelity | 99.78 % (vs. ideal tomography) | |
| Cascade reconciliation efficiency | f_EC about 1.16 | |

![Secret key rate versus channel loss](docs/figures/fig42a_skr.png)

*Secret key rate as a function of channel loss. The rate falls off exponentially with loss, as
expected from the attenuation of the mean photon number at the receiver.*

The integrated application running the end to end protocol (Alice as server, Bob as client), with live
logging, the key database, and the QBER monitor:

![User interface and real time monitoring dashboard](docs/figures/fig43_dashboard.png)

---

## Repository layout

```
.
├── qkd_app.py                     # Main application (tkinter): login, protocol orchestration, file transfer
├── qkd_channel.py                 # TCP channel with TLS 1.3 and mutual authentication, message framing
├── qkd_cascade_channel.py         # Cascade and privacy amplification layer over the TLS channel
├── qkd_bb84.py                    # BB84 helpers and QBER sampling (simulation fallback)
├── bob_workflow.py                # Bob side workflow: acquisition, segmented analysis, Cascade input
├── alice_sift_synchronized.py     # Alice side sifting against Bob's valid indices
├── measure_delay.py               # Utility to measure the Alice/Bob timing delay
├── gerar_certificados.py          # Generate EC P-384 certificates for TLS (run once per machine)
│
├── cascade/                       # Cascade error reconciliation algorithm (see Third-party code)
│
├── Alice_Control/                 # Alice side instrument control
│   ├── RIGOL_mode_sel.py          #   AWG mode selection
│   └── models/RIGOL_config.py     #   RIGOL DG5000 waveform generation
│
├── Bob_Control/                   # Bob side acquisition and quantum state analysis
│   ├── main.py                    #   Live monitoring (PyQt5 and pyqtgraph)
│   ├── qkd_acquisition.py         #   TimeTagger acquisition
│   └── models/
│       ├── acquisition.py         #   Acquisition loop (hardware and mock factory)
│       ├── analysis.py            #   Segmented analysis loop
│       ├── QState_TimeAnalysis.py #   Tomography, fidelity, QBER and MPN, time bin delay correction
│       ├── key_analysis.py        #   Events into sifted key
│       └── config.py, qkd_config.py  # Channels, detector efficiencies, QKD_MODE switch
│
├── legacy/                        # Earlier versions kept for reference (not imported anywhere)
└── docs/figures/                  # Figures used in this README
```

Roughly 9,000 lines of Python in total, of which about 6,600 are the active system (the rest are the
earlier versions now under `legacy/`).

---

## Hardware mode vs. mock mode

The system can run either against the real instruments or against recorded data, selected by a single
switch, `QKD_MODE`, in `Bob_Control/models/config.py` (and `qkd_config.py`):

- **`hardware`**: Alice drives the RIGOL AWG and reads the real key sets; Bob reads live events from
  the Swabian TimeTagger and runs the real time bin analysis pipeline (`split_processing`, then
  `event_processing`, then `events_into_key`).
- **`mock`**: the same pipeline runs on recorded detector data, so the full protocol can be replayed
  and demonstrated without the optical bench.

The characterisation results above (fidelity, key rate, QBER) come from the optical experiments. The
integrated end to end software was validated by running the complete protocol on the real hardware
setup using a replay acquisition; moving to a fully live, laser synchronised run is the main remaining
step (see [Status and limitations](#status-and-limitations)).

Large capture files, the detector databases, the TimeTagger installer, and the TLS certificates are
intentionally not included in this repository (see `.gitignore`).

---

## Running it

Requirements:

```bash
pip install -r requirements.txt
```

TLS certificates are generated once per machine and exchanged out of band (they are intentionally not
committed):

```bash
python gerar_certificados.py alice     # on Alice's machine
python gerar_certificados.py bob       # on Bob's machine
# then exchange the .crt files between the two machines and verify the fingerprints
```

Start the application on both sides:

```bash
python qkd_app.py
```

Alice opens the server; Bob enters Alice's IP and connects. From the GUI you can generate keys, watch
the QBER live, and transfer a file encrypted with the distilled key. The login uses demo credentials
(defined in `qkd_app.py` as salted hashes; the plaintext values are only meant for local testing).

For the standalone instrument monitors:

```bash
cd Bob_Control && python main.py             # live acquisition monitoring (PyQt5)
cd Alice_Control && python RIGOL_mode_sel.py # AWG control
```

---

## Authorship and acknowledgements

This work was developed by **Frederico José Vieira de Castro (m3mph1s)** and **Gonçalo Lobato
Teixeira** at QuLab, the Quantum Optics Laboratory at Instituto Superior Técnico.

A large part of the underlying work (the optical setup, the state generation and measurement hardware,
and the quantum state analysis such as tomography, fidelity, QBER and mean photon number estimation,
and time bin delay correction) comes from Gonçalo Lobato Teixeira's PhD research. The `Alice_Control/`
and `Bob_Control/` modules reflect that laboratory work.

My own contribution, as an undergraduate researcher at QuLab, was the integration and software layer
that turns the optical experiment into an operational prototype: the application and its interface
(`qkd_app.py`), the authenticated classical channel (`qkd_channel.py`), the Cascade and privacy
amplification layer over TLS (`qkd_cascade_channel.py`), the synchronised sifting and Bob side
workflow, and the mock/hardware plumbing that lets the whole pipeline run end to end.

Thanks to the people at QuLab and to the project's supervisors at IST.

---

## Third-party code

The `cascade/` package is an implementation of the Cascade reconciliation algorithm derived from the
open source [cascade-python](https://github.com/brunorijsman/cascade-python) project by Bruno Rijsman,
distributed under the Apache License 2.0. Credit for that algorithm's implementation belongs to its
original author; it is included here as the reconciliation backend for the QKD pipeline. See the
[`NOTICE`](NOTICE) file for attribution.

---

## Status and limitations

This is an integrated laboratory prototype:

- The individual protocol stages are connected, the state shared between the acquisition and analysis
  threads is protected with locks, the key processing pipeline has integrity checks, and Alice and Bob
  exchange exactly the information needed to align their sifted keys.
- The end to end software was demonstrated on the real hardware using a replay acquisition, not yet a
  fully live, laser synchronised run.
- Future work: robust optical and temporal synchronisation driven by the pulsed laser source,
  systematic measurements over the physical channel, a security analysis that derives the privacy
  amplification compression from the observed parameters, and a deployment architecture in which
  Alice's raw key material is never exposed to Bob.

## License

This project is licensed under the **Apache License, Version 2.0**. See the [`LICENSE`](LICENSE) and
[`NOTICE`](NOTICE) files. Apache-2.0 was chosen for consistency with the bundled `cascade/` component
(also Apache-2.0) and for its explicit patent grant and attribution terms.

Copyright 2026 Frederico José Vieira de Castro (m3mph1s) and Gonçalo Lobato Teixeira.

The `cascade/` directory is derived from third-party Apache-2.0 code by Bruno Rijsman and retains its
original attribution. See the [`NOTICE`](NOTICE) file.
