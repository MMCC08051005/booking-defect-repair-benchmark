# 根因说明与最小修复（Reference Solution）

本目录给出参考解 A（`solution/backend/app.py` + `solution/frontend/src/bookingClient.ts`），
另一套独立正确实现见 `solution/variant-unique/`（原子条件 UPDATE + DB CHECK 约束）。
两套实现使用完全不同的并发控制机制，均通过同一套独立黑盒 verifier。

## BUG-1 并发预约超卖

- **根因**：`create_reservation` 在 autocommit 模式下先 `SELECT capacity, booked`、
  检查 `booked < capacity`，再 sleep 模拟业务校验，最后 `INSERT` + `UPDATE booked = booked + 1`。
  三条语句分属不同事务，读与写之间存在竞态窗口；多线程并发时所有请求都读到同一个旧值，
  全部通过容量检查，写出超过 `capacity` 的预约与 `booked` 计数。
- **复现**：对 `capacity=1` 的时段用 6 个并发 HTTP POST 同时预约，初始工程出现多个 201。
- **修复 A**：`BEGIN IMMEDIATE` 获取 SQLite RESERVED 写锁后再读 `booked`，把业务耗时窗口
  纳入事务内，提交前其他写事务无法进入，因此恰好 1 个 201、其余 409。
- **修复 B（variant-unique）**：单条原子条件更新
  `UPDATE slots SET booked = booked + 1 WHERE id = ? AND booked < capacity`，
  以 `rowcount` 判定是否抢到名额，辅以 schema 层 `CHECK (booked >= 0 AND booked <= capacity)`。
- **不变量**：201 数量 == 该 slot `reservations` 有效行数 == `slots.booked` <= `capacity`。

## BUG-2 UTC / 本地时区跨日偏移

- **根因**：`starts_at` 存的是 UTC 时刻，但 `list_slots` 直接以 `starts_at[:10]` 与请求的
  `date` 比较，`tz` 参数被忽略；`local_date` / `local_start` 也直接回显 UTC 字符串。
- **复现**：`GET /api/slots?date=2026-12-31&tz=Asia/Shanghai` 在初始工程返回 slot 3/4/5/6，
  漏掉北京 12-31 00:00 与 00:30 的 slot 1/2，并把北京 2027-01-01 00:00 的 slot 6 错算进来。
- **修复**：用 `zoneinfo.ZoneInfo(tz)` 将 UTC `datetime` 转换到目标 IANA 时区后再取 `date()`
  与本地 `isoformat()`；非法时区返回 400。北京与 UTC 的日历边界因此各自正确。
- **多解兼容**：verifier 同时测 `Asia/Shanghai`（12-31 → slot 1,2,3,4,5）、`UTC`
  （12-31 → slot 3,4,5,6）与 `America/New_York`（EST，12-31 → slot 4,5,6），
  硬编码单一 `+08:00` 偏移无法通过。

## BUG-3 取消订单未原子释放名额

- **根因**：`cancel_reservation` 先读 reservation 状态，再在独立 autocommit 语句中
  `DELETE` 与 `UPDATE booked = booked - 1`，既无写锁也无状态条件。并发两次取消同一 id
  都会读到 `confirmed`、都返回 200、都减一次 `booked`，导致 `booked` 变负、凭空多出名额，
  进而可被再次超卖预约。
- **修复 A**：`BEGIN IMMEDIATE` + 状态检查 + 条件状态更新
  `UPDATE reservations SET status='cancelled' WHERE id=? AND status='confirmed'`
  校验 `rowcount`，仅当真实影响 1 行时才递减 `booked`；重复取消返回 409。
- **修复 B**：条件状态更新的 `rowcount` 判定 + 条件 `UPDATE ... AND booked > 0`，
  配合 `CHECK` 约束阻断负数。
- **不变量**：取消后 `booked` == 该 slot 剩余 confirmed 预约数，且重复取消不产生二次释放。

## BUG-4 前端乐观更新失败未回滚

- **根因**：`applyOptimisticReserve` / `applyOptimisticCancel` 在 `catch` 中保留了乐观状态，
  只设置错误提示；当服务端返回 409 时，界面继续显示 phantom 预约与已扣减的剩余名额。
- **修复**：`catch` 分支返回操作前的 `snapshot` 原快照并携带 `error`，成功分支才用服务端
  权威记录替换占位数据。
- **黑盒判定**：`npm test` 只调用公开的 `MutationApi` 行为契约，注入失败 commit 并断言
  状态回滚；不检查源码写法、锁类型或 DOM 类名。

## 既有功能回归保护

日历浏览（`GET /api/slots`）、用户列表（`GET /api/users`）、预约记录
（`GET /api/reservations`）、搜索（`GET /api/search`）与前端页面结构均保持原契约；
verifier 对这四组只读接口设独立回归用例，任何破坏旧接口或旧行为的修复都会 FAIL。
