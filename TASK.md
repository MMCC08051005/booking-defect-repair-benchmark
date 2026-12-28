# 任务书：在线预约系统「时段超卖、时区错位与取消回滚」复合缺陷修复

## 1. 背景与故障现象

一套在线预约系统（FastAPI + SQLite + React/Vite/TypeScript）已能正常启动，支持日历浏览、
按时区查看时段、预约、取消、用户记录与全文搜索。上线前压测与用户反馈暴露出 **4 个跨前后端
耦合缺陷**，需要在不破坏既有功能的前提下逐一修复：

| 编号 | 层面 | 故障现象 |
|---|---|---|
| BUG-1 | 后端并发 | 容量为 1 的时段被 6 个请求同时预约时，出现多个 201，实际预约数与 `slots.booked` 超过容量（超卖） |
| BUG-2 | 后端时区 | 按 `date=2026-12-31&tz=Asia/Shanghai` 查询日历，漏掉北京 12-31 00:00/00:30 的时段，却混入北京次日 00:00 的时段；`tz` 参数被忽略 |
| BUG-3 | 后端取消 | 对同一预约并发重复取消，多个取消都返回 200，`booked` 被多次递减为负数，凭空释放名额并可再次被超卖 |
| BUG-4 | 前端交互 | 预约/取消请求被服务端拒绝（409）后，乐观更新没有回滚，界面继续显示 phantom 预约与已扣减的剩余名额 |

## 2. 复现路径（初始含 bug 工程）

### 一键启动
```bat
workspace\start.bat
```
或手动：
```bash
cd workspace/backend
python -m uvicorn app:app --host 127.0.0.1 --port 8000
# 另开终端
cd workspace/frontend
npm install && npm run dev
```
后端使用 `BOOKING_DB` 环境变量指定 SQLite 文件（默认 `workspace/backend/booking.sqlite3`），
首次启动自动建表并写入确定性种子数据（3 个用户、6 个跨 UTC/本地日边界的时段，预约表为空）。

### BUG-1 复现
```bash
python -c "
import concurrent.futures, httpx
url='http://127.0.0.1:8000/api/reservations'
with concurrent.futures.ThreadPoolExecutor(max_workers=6) as p:
    codes=list(p.map(lambda u: httpx.post(url,json={'slot_id':1,'user_id':u}).status_code,[1,2,3,1,2,3]))
print(codes)"
sqlite3 workspace/backend/booking.sqlite3 "SELECT COUNT(*) FROM reservations WHERE slot_id=1; SELECT booked FROM slots WHERE id=1;"
```
初始工程典型输出：`[201, 201, 201, 201, 201, 201]`，有效预约数与 `booked` 均为 6 > capacity 1。

### BUG-2 复现
```bash
curl "http://127.0.0.1:8000/api/slots?date=2026-12-31&tz=Asia/Shanghai"
```
初始工程返回 slot 3/4/5/6；正确结果应为 slot 1/2/3/4/5（slot 1/2 为 `2026-12-30T16:00/16:30Z`
即北京 12-31 00:00/00:30，slot 6 为 `2026-12-31T16:00Z` 即北京 2027-01-01 00:00）。

### BUG-3 复现
先预约 slot 4 得到 `res_id`，再并发 6 次 `POST /api/reservations/{res_id}/cancel`：
初始工程多次返回 200，随后 `slots.booked` 变为负数，slot 4 可再次被超卖。

### BUG-4 复现
```bash
cd workspace/frontend && npm run verify:frontend
```
初始工程 `npm run build` 通过，但 `npm test` 在 `reserve-failure-rollback` 处 FAIL
（`booked` 保持 1、乐观预约未移除），退出码 1。

## 3. 公开 API 契约（不得破坏）

- `GET /api/health` → `{"status":"ok"}`
- `GET /api/users` → `[{"id","name","email"}]`（3 条种子用户）
- `GET /api/slots?date=YYYY-MM-DD&tz=<IANA>` → 按目标时区本地日期归组的时段列表，
  每项含 `id, service, starts_at, local_start, local_date, duration_min, capacity, booked, remaining`；
  非法 `tz` 返回 400
- `GET /api/slots/{slot_id}` → 单个时段；不存在返回 404
- `GET /api/reservations?user_id=&slot_id=` → 预约列表，每项含 `id, slot_id, user_id, status, note, created_at`
- `GET /api/search?q=` → 按服务名/用户名/预约备注搜索，返回匹配行
- `POST /api/reservations` body `{"slot_id","user_id","note"}` → 成功 201 返回预约对象；
  容量已满 409 `slot_full`；不存在 404
- `POST /api/reservations/{res_id}/cancel` → 成功 200 `{"id","status":"cancelled"}`；
  重复取消 409 `already_cancelled`；不存在 404

并发与取消后的系统不变量（仅通过 HTTP 与 SQLite 最终计数判定）：
1. `count(confirmed reservations for slot) == slots.booked <= capacity`
2. 重复取消只释放一次名额，且第二个及之后的取消返回 409
3. 日历按请求 IANA 时区正确分日，`Asia/Shanghai`、`UTC`、`America/New_York` 各自一致

前端乐观更新行为契约（由 `npm run verify:frontend` 黑盒执行，不检查源码写法/锁类型/DOM 类名）：
- 请求被拒绝时，返回**操作前的完整快照**并给出非空 `error`
- 请求成功时，用服务端权威记录替换乐观占位数据

## 4. 验收标准对齐

| # | 平台验收标准 | 本仓库对应物 |
|---|---|---|
| AC-1 | 任务说明、初始 workspace、参考解、verifier 齐全 | `TASK.md`、`workspace/`、`solution/`、`verifier/` |
| AC-2 | 环境能独立启动并稳定复现 | `workspace/start.bat` / `start.sh`、确定性种子、3 组对照日志 |
| AC-3 | verifier 独立设计复核，覆盖功能与回归，含正确性/性能/交互 | `verifier/test_blackbox.py` 5 组用例：6 线程并发抢约、6 线程重复取消、多时区日边界、既有只读/搜索回归、前端构建与行为回滚 |
| AC-4 | 不完整实现与规避测试不通过；不同正确实现均通过 | 3 组实测日志：初始 FAIL、假修复/规避变体 FAIL、方案 A(事务锁) 与方案 B(原子条件 UPDATE+CHECK) 全 PASS |
| AC-5 | 附来源与授权说明 | `LICENSE` + `LICENSE-AND-PROVENANCE.md`（MIT 覆盖 AI 训练/评测/改写，零真实数据与凭证） |

## 5. 独立验证命令

```bash
python verifier/verify.py --backend workspace/backend \
  --frontend workspace/frontend --tag buggy --log logs/01-buggy-FAIL.log

python verifier/verify.py --backend solution/backend \
  --frontend solution/frontend --tag solution-A --log logs/03-valid-solution-A-PASS.log

python verifier/verify.py --backend solution/variant-unique \
  --frontend solution/frontend --tag solution-B --log logs/03-valid-solution-B-PASS.log
```
verifier 启动目标后端到随机端口、使用一次性 SQLite 数据库，仅通过并发 HTTP、公开 API 返回、
SQLite 最终计数与前端构建/行为测试退出码判定，不读取被测源码、不检查锁类型或 DOM 类名。
