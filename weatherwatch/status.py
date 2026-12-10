#!/usr/bin/env python3.11
# -*- coding: utf-8 -*-
"""
status API entry point
"""

from api.StatusApi import StatusApi

if __name__ == "__main__":
    StatusApi().serve()
