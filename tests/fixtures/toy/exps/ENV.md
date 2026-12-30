# 环境台账

### env: system-python
where: local
how: 本机的 python3，只用标准库，无需激活
versions: python 3.9 或更新
witness: python3 -c "import sys; print('WITNESS', sys.version.split()[0])"
expect: ^WITNESS 3\.
validated: 2026-12-17
