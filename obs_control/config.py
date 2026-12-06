import tomllib
from pathlib import Path

def load_config(path):
    cfg = tomllib.loads(Path(path).read_text())
    if set(cfg['scenes']) != set('IGBO') or len(set(cfg['scenes'].values())) != 4:
        raise ValueError('Configure four distinct scenes under I, G, B, O')
    return cfg
