
import inspect, json
from fundana.screen import engine as E, thresholds as T
print(inspect.signature(E._formal_board_counts))
print(inspect.getsource(E._formal_board_counts))
print("FORMAL_BOARD_QUOTA_MODE", getattr(T, "FORMAL_BOARD_QUOTA_MODE", None))
for k in dir(T):
    if "BOARD" in k or "FORMAL" in k: print(k, getattr(T, k))
