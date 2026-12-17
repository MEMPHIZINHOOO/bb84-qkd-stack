#!/usr/bin/env python3

import sys
import os
import time
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'Bob_Control'))

from Bob_Control.models import config
config.QKD_MODE = 'mock'
from Bob_Control.models.config import ALICE_ROUND_BITS, TARGET_SIFTED_BITS

from Bob_Control.models.state import stop_event
from bob_workflow import BobWorkflow
from alice_sift_synchronized import alice_sift_synchronized

def test_workflow():
    
    print("=" * 80)
    print("TESTE DO WORKFLOW COMPLETO COM MOCK DATA")
    print("=" * 80)
    
    print("\n[TESTE] 1. Criando BobWorkflow...")
    bob_wf = BobWorkflow(log_fn=lambda m: print(f"  {m}"))
    
    print("\n[TESTE] 2. Iniciando threads...")
    bob_wf.start_acquisition_and_analysis()
    print("  Aguardando 2 segundos para as threads iniciarem...")
    time.sleep(2)
    
    print("\n[TESTE] 3. Simulando dados de Alice...")
    raw_a = ('01' * ((ALICE_ROUND_BITS + 1) // 2))[:ALICE_ROUND_BITS]
    bases_a = ('0011' * ((ALICE_ROUND_BITS + 3) // 4))[:ALICE_ROUND_BITS]
    decoy = '1' * ALICE_ROUND_BITS
    
    print(f"  raw_a: {len(raw_a)} bits")
    print(f"  bases_a: {len(bases_a)} bits")
    print(f"  decoy: {len(decoy)} bits")
    
    bob_wf.set_alice_data(raw_a, bases_a, decoy)
    
    print("\n[TESTE] 4. Aguardando análise (timeout=120s)...")
    analysis_result = bob_wf.wait_for_analysis(timeout=120)
    
    if analysis_result is None:
        print("  ❌ TIMEOUT - Análise não completou")
        return False
    
    print(f"  ✓ Análise completa!")
    print(f"    - Valid indices: {len(analysis_result['valid_indices'])}")
    print(f"    - Sifted key: {len(analysis_result['sifted_key'])} bits")
    print(f"    - Bases B: {len(analysis_result['bases_b'])} bits")
    
    if len(analysis_result['valid_indices']) < TARGET_SIFTED_BITS:
        print("  ❌ Bits insuficientes para continuar")
        return False
    
    print("\n[TESTE] 5. Alice faz sifting sincronizado...")
    try:
        sifted = alice_sift_synchronized(
            raw_a=raw_a,
            bases_a=bases_a,
            decoy=decoy,
            valid_indices=analysis_result['valid_indices']
        )
        print(f"  ✓ Sifting sincronizado completo!")
        print(f"    - raw_a_sifted: {len(sifted['raw_a_sifted'])} bits")
        print(f"    - bases_a_sifted: {len(sifted['bases_a_sifted'])} bits")
        print(f"    - decoy_sifted: {len(sifted['decoy_sifted'])} bits")
    except Exception as e:
        print(f"  ❌ Erro no sifting: {e}")
        return False
    
    print("\n[TESTE] 6. Bob recebe dados cortados de Alice...")
    bob_wf.receive_alice_sifted_data(sifted)
    print(f"  ✓ Dados armazenados")
    
    print("\n[TESTE] 7. Verificando se está pronto para Cascade...")
    cascade_input = bob_wf.get_cascade_input()
    
    if cascade_input is None:
        print("  ❌ Dados incompletos para Cascade")
        return False
    
    print(f"  ✓ Pronto para Cascade!")
    print(f"    - sifted_key: {len(cascade_input['sifted_key'])} bits")
    print(f"    - bases_b: {len(cascade_input['bases_b'])} bits")
    print(f"    - bases_a: {len(cascade_input['bases_a'])} bits")
    print(f"    - decoy_sifted: {len(cascade_input['decoy_sifted'])} bits")
    
    if (len(cascade_input['sifted_key']) == len(cascade_input['bases_b']) ==
        len(cascade_input['bases_a']) == len(cascade_input['decoy_sifted'])):
        print(f"\n  ✓ SUCESSO! Todos os dados sincronizados:")
        print(f"    Comprimento final: {len(cascade_input['sifted_key'])} bits")
    else:
        print(f"\n  ❌ ERRO: Tamanhos não coincidem!")
        return False
    
    print("\n[TESTE] 8. Parando workflow...")
    bob_wf.stop()
    print(f"  ✓ Workflow parado")
    
    print("\n" + "=" * 80)
    print("✓ TESTE COMPLETO COM SUCESSO!")
    print("=" * 80)
    return True

if __name__ == '__main__':
    try:
        success = test_workflow()
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"\n❌ ERRO: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
