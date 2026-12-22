"""
GEOLib Library
"""

__version__ = "2.9.1"

from .models import *

import logging

logging.getLogger(__name__).addHandler(logging.NullHandler())
