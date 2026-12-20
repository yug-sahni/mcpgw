"""Dataset (M6): the evaluation corpus, benchmark queries and their dev/test split."""

from mcpgw.dataset.livemcpbench import LIVEMCPBENCH_COMMIT, build_livemcpbench
from mcpgw.dataset.split import assign_splits

__all__ = ["LIVEMCPBENCH_COMMIT", "assign_splits", "build_livemcpbench"]
