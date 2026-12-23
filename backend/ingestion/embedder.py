"""Re-export from shared for backward compatibility."""

from shared.embedder import Embedder, HashEmbedder, HttpEmbedder, make_embedder

__all__ = ["Embedder", "HashEmbedder", "HttpEmbedder", "make_embedder"]
