#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gzio — прозрачное чтение сжатых (.gz) рядов данных.
read-функции скриптов вызывают open_txt(path): файл ищется как path,
затем path+'.gz'; .gz открывается через gzip автоматически."""
import os, gzip

def resolve(path):
    if os.path.exists(path):
        return path
    if os.path.exists(path + '.gz'):
        return path + '.gz'
    return path

def open_txt(path, mode='rt'):
    p = resolve(path)
    if p.endswith('.gz'):
        return gzip.open(p, mode, errors='ignore')
    return open(p, mode)
