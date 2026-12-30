#!/bin/zsh
cd "${0:A:h}"
python3 digest.py && open Signal.eml
