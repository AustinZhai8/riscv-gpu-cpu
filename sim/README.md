# Test kit

Run every test from this folder with one script:

    python run.py list            show all tests
    python run.py alu             run one test
    python run.py all --upto 5    run everything up to session 5
    python run.py first --wave    also save the signals for GTKWave

`model.py` is a small Python version of the processor. The tests run a program
on the model and on the hardware, then report the first difference. The
`spike` test checks the model itself against Spike.

`run.py`, `tb_core.sv` and `tb_soc.sv` are supplied files. Leave them as they
are.
