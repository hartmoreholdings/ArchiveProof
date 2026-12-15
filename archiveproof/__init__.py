"""ArchiveProof — whole-archive contradiction & timeline engine.

The entire archive goes into ONE SubQ Savant request (4M-token context);
every quoted claim is then verified deterministically, verbatim, against
its cited source document.
"""

__version__ = "1.0.0"
