# Fieldline Studio V4.0

商业清洁机器人产品决策与工程协作空间。每项工作始于客户结果、产品机会或工程变化，结束于一项有责任人、适用范围和复审条件的决定。

本仓库实现大纲中的首期完整办理版本：独立建档、三条业务路径、受控文件导入、经济性核算、隔离 Harness、独立复核、站点观察、撤权、审计导出和 G1 可重复检查。

## 本地运行

```bash
python3 -m pip install -r backend/requirements.txt
cd frontend && npm install && npm run build && cd ..
cd backend
python3 manage.py migrate
python3 manage.py seed_demo
python3 manage.py runserver 127.0.0.1:8000
```

浏览器打开 http://127.0.0.1:8000 。本地账号：

- `linxiao` 产品经理
- `zhouheng` 系统工程师
- `chenke` 研发
- `zhaoning` 交付
- `guqing` 独立复核
- `platform` 平台值守

口令均为 `fieldline`。

如已配置 PostgreSQL，设置 `DATABASE_URL=postgres://...` 以及 `PGDATABASE`、`PGUSER`、`PGPASSWORD`、`PGHOST`、`PGPORT`。

## 三条路径

- `DEC-017` 双车共享站排程
- `DEC-018` M6 硬件变化
- `DEC-019` 夜班补扫调查

## 命令行

```bash
python3 cli/fieldline queue
python3 cli/fieldline show DEC-017
```

## 测试

```bash
cd backend && python3 -m pytest -q
```

## 边界

- 独立 Web、API 与 CLI 共享同一档案号
- 未接通的外部系统保持未读取，第一版用受控文件导入
- 禁止写回、控车、改判据和自动发布
- 关闭模型后仍可浏览依据并重放确定性规则
- 样本办理不能替代真实客户验收
