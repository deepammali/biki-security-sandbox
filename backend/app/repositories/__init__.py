"""Data-access layer: every database query lives here.

Repositories read and stage changes (add / flush) but never commit: the
service calling them decides where the transaction ends.
"""
