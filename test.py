

import threading
import time

from bob_workflow import BobWorkflow
from Bob_Control.models.config import N_POINTS
from Bob_Control.models.state import (
    buffer_lock,
    current_round_data,
    data_buffer,
    latest_result,
    round_data_lock,
    stop_event,
)


def _thread_error(args):
    print(
        f'[TEST] Excecao na thread {args.thread.name}: '
        f'{args.exc_type.__name__}: {args.exc_value}'
    )


def main(timeout=None):
    threading.excepthook = _thread_error

    workflow = BobWorkflow(log_fn=lambda message: print(message))

    print('[TEST] A iniciar acquisition_loop + analysis_loop sem GUI.')
    print('[TEST] Breakpoint recomendado: analysis.py em latest_result["value"] = result')
    workflow.start_acquisition_and_analysis()

    deadline = time.time() + timeout if timeout is not None else None
    last_status = 0.0
    blocks_received = 0
    bits_received = 0
    acquisition_finished_at = None

    try:
        while not stop_event.is_set():
            now = time.time()
            if deadline is not None and now >= deadline:
                print(f'[TEST] Timeout de {timeout}s.')
                return 1

            with round_data_lock:
                queue_size = len(
                    current_round_data.setdefault('analysis_queue', [])
                )

            if queue_size:
                result = workflow.wait_for_analysis(timeout=1)
                if result is not None:
                    block_bits = len(result.get('sifted_key', ''))
                    blocks_received += 1
                    bits_received += block_bits
                    print(
                        f'[TEST] Bloco {blocks_received} recebido: '
                        f'{block_bits} bits, '
                        f'{len(result.get("valid_indices", []))} indices, '
                        f'{result.get("segments", 0)} segmentos.'
                    )

            if now - last_status >= 1.0:
                with buffer_lock:
                    buffer_size = len(data_buffer)
                print(
                    f'[TEST] buffer={buffer_size} '
                    f'latest_result={latest_result["value"] is not None} '
                    f'queue={queue_size} '
                    f'blocos={blocks_received} '
                    f'bits={bits_received}'
                )
                last_status = now

            acquisition_thread = workflow._threads[0]
            if not acquisition_thread.is_alive():
                if acquisition_finished_at is None:
                    acquisition_finished_at = now
                    print(
                        '[TEST] Aquisicao chegou ao fim; '
                        'a aguardar a analise e a fila.'
                    )

                with buffer_lock:
                    buffer_size = len(data_buffer)
                with round_data_lock:
                    queue_size = len(
                        current_round_data.setdefault('analysis_queue', [])
                    )

                if (
                    queue_size == 0
                    and buffer_size < N_POINTS
                    and now - acquisition_finished_at >= 2.0
                ):
                    print(
                        '[TEST] Mock completo: '
                        f'{blocks_received} blocos, '
                        f'{bits_received} bits, '
                        f'{buffer_size} eventos residuais no buffer.'
                    )
                    return 0

            time.sleep(0.05)

    except KeyboardInterrupt:
        print('\n[TEST] Interrompido pelo utilizador.')
        return 130

    finally:
        workflow.stop()
        for thread in workflow._threads:
            thread.join(timeout=2)
        print('[TEST] Threads paradas.')


if __name__ == '__main__':
    raise SystemExit(main())
