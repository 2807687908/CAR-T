# -*- coding: utf-8 -*-
"""测试包引导：把 backend 加入 sys.path，使 `from app import ...` 可用。

运行方式（在 backend 目录下）：
    py -3.7 -m unittest discover -s tests -t . -v
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
