#!/bin/bash
cd /home/user/polyedge
tar czf vm/bootstrap.tgz data/klines_*.pkl data/crypto_*.pkl $(ls data/rw_snap/*.pkl | sort | tail -n 6)
tar czf vm/polyedge_vm.tar.gz -C vm vm_setup.sh bootstrap.tgz
ls -la vm/bootstrap.tgz vm/polyedge_vm.tar.gz
tar tzf vm/polyedge_vm.tar.gz
