# Fieldline Studio V4.0

商业清洁机器人产品决策与工程协作空间。每项工作始于客户结果、产品机会或工程变化，结束于一项有责任人、适用范围和复审条件的决定。

本仓库按《Fieldline V4.0》设计大纲实现首个可独立运行版本：空库建档、方案比较、不研发出口、隔离 Harness、独立复核、站点回访和档案导出。演示样本均已标明，不能替代业务验收。

## 本地运行

```bash
python3 -m pip install -r backend/requirements.txt
cd backend
python3 manage.py migrate
python3 manage.py seed_demo
python3 manage.py runserver 127.0.0.1:8000
```

另开一个终端：

```bash
cd frontend
npm install
npm run dev
```

浏览器打开 http://127.0.0.1:5173 。测试身份口令均为 `fieldline`。

生产式单进程：

```bash
cd frontend && npm run build
cd ../backend && python3 manage.py runserver 127.0.0.1:8000
```

## 命令行

```bash
python3 cli/fieldline queue
python3 cli/fieldline show DEC-017
```

## 测试

```bash
cd backend && python3 -m pytest -q
```

## 首期边界

- 独立 Web、API 与 CLI 共享同一档案号
- 开发期使用受限测试租户，不接入企业 OIDC
- 本地默认 SQLite，事务语义按可替换到 PostgreSQL 的方式组织
- 只读外部来源；禁止写回、控车、改判据和自动发布
- 关闭模型后仍可浏览依据并重放确定性排程规则
