
import time as t
from Bob_Control.models.state import data_buffer, buffer_lock, stop_event
from Bob_Control.models.config import QKD_MODE, MOCK_TTBIN_FILES, N_POINTS

def acquisition_loop_mock(ttbin_file_index=0):
    try:
        try:
            from Swabian import TimeTagger
        except ImportError:
            import TimeTagger

        ttbin_path = MOCK_TTBIN_FILES[ttbin_file_index]
        print(f"[MOCK] Carregando dados de: {ttbin_path}")
        
        reader = TimeTagger.FileReader(ttbin_path)
        print(f"[MOCK] FileReader criado com sucesso")
        
        chunk_count = 0
        while not stop_event.is_set():
            tags = reader.getData(1e4)
            
            if tags is None or tags.size == 0:
                print(f"[MOCK] Fim dos dados: {chunk_count} chunks lidos")
                break
            
            ts = tags.getTimestamps()
            ch = tags.getChannels()
            
            dt = (ts[-1] - ts[0]) * 1e-12
            t.sleep(dt)  
            
            with buffer_lock:
                data_buffer.extend(zip(ts, ch))
                buf_size = len(data_buffer)

            chunk_count += 1
            if chunk_count % 10 == 0:
                print(f"[MOCK] {chunk_count} chunks, buffer: {buf_size} eventos")

            if buf_size >= N_POINTS:
                print(f"[MOCK] Buffer completo ({buf_size} eventos). A aguardar analise.")
                while not stop_event.is_set():
                    with buffer_lock:
                        if len(data_buffer) < N_POINTS:
                            break
                    t.sleep(0.01)

        print(f"[MOCK] Aquisicao terminada. Total: {len(data_buffer)} eventos")
        
    except Exception as e:
        print(f"[MOCK] ERRO: {e}")
        raise

def get_acquisition_loop():
    if QKD_MODE == 'mock':
        print(f"[FACTORY] Usando MOCK acquisition loop")
        return acquisition_loop_mock
    elif QKD_MODE == 'hardware':
        print(f"[FACTORY] Usando HARDWARE acquisition loop")
        from Bob_Control.models.acquisition import acquisition_loop
        return acquisition_loop
    else:
        raise ValueError(f"QKD_MODE inválido: {QKD_MODE} (use 'mock' ou 'hardware')")
