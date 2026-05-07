"""sf3.attention — attention-residual update primitives (plan §3)."""

from sf3.attention.cross import CrossAttention
from sf3.attention.mhc_constraint import MHCConstrainer
from sf3.attention.multiway import MultiwayAttention

__all__ = ["MultiwayAttention", "CrossAttention", "MHCConstrainer"]
