# Fieldline Studio V4.0

商业清洁机器人产品决策与工程协作空间。每项工作始于客户结果、产品机会或工程变化，结束于一项有责任人、适用范围和复审条件的决定。

本仓库实现大纲中的首期办理版本，并补上平台运行模块：来源连接器、工作队列、恢复演练、三条业务路径、隔离 Harness、独立复核和 G1 检查。

## 本地运行

```bash
python3 -m pip install -r backend/requirements.txt
cd frontend && npm install && npm run build && cd ..
cd backend
python3 manage.py migrate
python3 manage.py seed_demo
python3 manage.py runserver 127.0.0.1:8000
```

浏览器打开 http://127.0.0.1:8000 。本地账号：`linxiao`、`zhouheng`、`chenke`、`zhaoning`、`guqing`、`platform`，口令均为 `fieldline`。

## 平台命令

```bash
python3 cli/fieldline queue
python3 cli/fieldline show DEC-017
python3 cli/fieldline worker
python3 cli/fieldline backup
cd backend && python3 manage.py run_worker
```

## 测试

```bash
cd backend && python3 -m pytest -q
```

## 边界

- 独立 Web、API 与 CLI 共享同一档案号
- 外部系统通过授权导出读取；离线时保持未读取
- 禁止写回、控车、改判据和自动发布
- 撤权后的授予不会随备份恢复重新生效
- 样本办理不能替代真实客户验收
