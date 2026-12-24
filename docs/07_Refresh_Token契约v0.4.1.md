# 07 Refresh Token 契约 v0.4.1

> 版本：v0.4.1
> 状态：已定版
> 对应分支：feature/v0.4.1-refresh-token
> 依赖：v0.4.0 已发布（含审计/限流基建）；v0.1.0 现有 access token 链路
> 基础路径：`/api/v1`；统一错误格式 `{"detail": "..."}`
> 触发：D-005 原写「refresh token v0.5.0 评估」，v0.4.0 稳定后提前落地为 v0.4.1（见 01 路线图同步）

## 1. 目标与范围

v0.1.0 只有短期 access token（60 分钟），过期后用户必须重新登录——体验差，且前端无法静默续期。v0.4.1 补齐 refresh token：长期凭证用于静默换新 access token，配合轮换、吊销、重放检测，形成完整的认证安全闭环。

**本期范围（In）：**
- `refresh_tokens` 表持久化，存哈希不存明文
- 登录响应增加 `refresh_token`
- `POST /auth/refresh`：用 refresh token 换新 access + 新 refresh（轮换）
- `POST /auth/logout`：吊销当前 refresh token（单设备登出）
- `POST /auth/logout-all`：吊销该用户全部 refresh token（全设备登出）
- 轮换（rotation）+ 重放检测（reuse detection）+ 并发刷新竞争处理
- 审计：refresh 成功/失败、logout、重放安全事件
- 向后兼容：access token 机制不变；`/login` 响应新增字段是增量，不破坏 v1 契约（D-006）

**非本期范围（Out）：**
- access token 的服务端即时吊销（保持无状态，过期自然失效，最长 60 分钟窗口——见 D-026 权衡）
- 多设备登录管理 UI
- refresh token 过期行的定时清理（v0.4.1 数据量极小，刷新时顺手清即可，不引入定时任务）

## 2. 核心设计权衡

### 2.1 refresh token 用「不透明随机串」而非 JWT

| 维度 | JWT refresh | Opaque 随机串（推荐） |
|---|---|---|
| 状态 | 无状态，自包含 | 有状态，必须查库 |
| 吊销 | 需维护黑名单（多一套存储 + 一致性） | 删行/标记 revoked 即吊销，天然支持 |
| DB 泄露风险 | token 自包含，泄露即可用 | 只存哈希，DB 泄露 ≠ token 可用 |
| 并发/轮换 | 难（无状态下轮换要比对） | 简单（行级条件更新） |

**决策：refresh token = opaque 随机串（`secrets.token_urlsafe(32)`），DB 只存 `sha256` 哈希。**


### 2.2 轮换（rotation）+ 重放检测（reuse detection）

**轮换**：每次 `/refresh` 成功，旧 refresh token 作废（`revoked_at` 标记），发一个全新的。

**为什么轮换**：refresh token 若被窃取，攻击者可一直用它换新 access token。轮换后，只要合法用户正常刷新一次，旧 token 就失效——攻击者手里的那个也废了，缩小泄露窗口。

**重放检测**：如果一个**已被轮换作废**（`revoked_at` 非空）的 refresh token 再次被使用，说明 token 泄露了——正常客户端永远不会用旧 token。这是安全事件：
1. 吊销该用户**所有** refresh token（强制全部重新登录）
2. 记审计（action=`refresh_reuse`，安全事件级别）
3. 返回 401（对外不区分，防枚举）


### 2.3 并发刷新竞争处理

**场景**：前端两个 tab 同时发起 `/refresh`，携带同一个 refresh token。必须保证**只有一个成功**，不能产生两个都有效的新 token（否则轮换失效）。

**方案：条件更新 + 检查影响行数（乐观锁，跨库通用）**

事务内：  
UPDATE refresh_tokens  
SET revoked_at = now()  
WHERE id = :id AND revoked_at IS NULL    -- 关键：只更新仍 active 的行  
检查 affected rows：  
= 1 → 我抢到了，插入新行，返回新 token 对  
= 0 → 被并发请求抢先轮换了 → 返回 401（前端用新返回的 token 重试）  

**为什么不用 `SELECT ... FOR UPDATE`**：SQLite 不支持 `FOR UPDATE`（会忽略），PG 支持。为了「一套代码跨 SQLite/PG」（D-002 的约定），用「条件 UPDATE + 检查 rowcount」的乐观锁，两者行为一致，不依赖方言特性。

**重放检测与并发竞争的区分**（关键，避免误伤）：
- 查到行时 `revoked_at IS NULL` → active，可能是并发竞争 → 走条件更新，失败者 401（正常重试）
- 查到行时 `revoked_at IS NOT NULL` → 已作废 → 这是重放 → 触发全量吊销 + 审计


### 2.4 access token 不做服务端即时吊销（D-026）

**取舍**：登出/改密码后，已签发的 access token 在过期前（最长 60 分钟）仍然有效。要不要做 access token 黑名单？

**不做**，理由：
1. 破坏无状态：每个请求都要查黑名单，失去 JWT 扛并发的优势，退化成 session。
2. 窗口可接受：60 分钟，且 access token 权限下（不能换 refresh token，不能登出别人），泄露危害有限。
3. 真正敏感操作（登出、改密码）的危害已通过「吊销 refresh token」堵住——攻击者拿不到新 access token，60 分钟后自然失效。
4. 若业务需要即时失效，可缩短 access token 过期时间（配置可调），比引入黑名单简单。

**面试怎么讲**：
> 「登出后 access token 还能用 60 分钟，这是故意的权衡。做 access token 黑名单会让每个请求都查库，JWT 的无状态优势就没了。而 access token 不能用来换 refresh token，所以即使泄露，攻击者最多用 60 分钟，且拿不到长期凭证。真要更短窗口，把 ACCESS_TOKEN_EXPIRE_MINUTES 调小就行——用配置解决，不引入复杂度。」

## 3. 设计决策（ADR）

### D-024：refresh token 用 opaque 随机串 + 存哈希（见 §2.1）
### D-025：轮换 + 重放检测 + 乐观锁并发控制（见 §2.2 / §2.3）
### D-026：access token 不做服务端即时吊销，保持无状态（见 §2.4）
### D-027：refresh 失败统一返 401，不区分「不存在/过期/已吊销」
- 与 v0.1.0 防用户名枚举、v0.4.0 IDOR 返 404 同思路：不泄露 token 是否存在，防枚举与探测。
- 唯一例外：重放检测触发时**内部**做全量吊销 + 审计，但**对外仍返 401 invalid refresh token**，不暴露「我检测到重放了」。

### D-028：登出分单设备（/logout）与全设备（/logout-all）
- `/logout`：body 带 `refresh_token` → 只吊销这一个（这台设备登出，其他设备保持登录）。
- `/logout-all`：需 Bearer access token → 吊销该用户所有 refresh token。
- 理由：单设备登出是日常操作，不应影响其他设备；全设备登出是「账号可能被盗」的应急操作。

## 4. 数据模型（新增 1 张表，Alembic 迁移）

### refresh_tokens

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | BigInteger | PK, autoincrement | 内部主键（SQLite 用 INTEGER 变体，同 users 表） |
| token_hash | String(64) | unique, not null | sha256(token) 十六进制；唯一索引支撑查询 |
| user_id | BigInteger | FK→users.id, not null, index | 所属用户 |
| expires_at | DateTime | not null, index | 过期时间（REFRESH_TOKEN_EXPIRE_DAYS） |
| revoked_at | DateTime | nullable | 作废时间（轮换/登出/重放时填）；null = active |
| created_at | DateTime | not null, server_default | 创建时间 |
| ip | String(45) | nullable | 签发时客户端 IP（取证用） |
| user_agent | String(255) | nullable | 签发时 UA（取证用） |

> 索引：`token_hash` 唯一（查 token）；`user_id`（登出/全量吊销）；`expires_at`（顺手清理过期行）。

## 5. 数据结构（schema 契约）
Token（扩展，向后兼容，新增字段）:  
access_token: str  
token_type: str = "bearer"  
expires_in: int  
refresh_token: str          # 新增：登录时签发  

RefreshRequest:  
refresh_token: str  

RefreshResponse:  
access_token: str  
token_type: str = "bearer"  
expires_in: int  
refresh_token: str          # 轮换后的新 refresh token  

LogoutRequest:  
refresh_token: str  

> `Token` 新增 `refresh_token` 是增量字段，不破坏既有调用方（D-006）：现有测试断言 `access_token` 存在仍通过。

## 6. API 契约

### 6.1 POST /api/v1/auth/login（变更：响应增加 refresh_token）
- 认证：免认证，按 IP 限流（已有）
- 成功 200：`Token`（含 `refresh_token`），同时写一条 `refresh_tokens` 行（active）
- 错误：不变（401 invalid credentials / 429）

### 6.2 POST /api/v1/auth/refresh（新增）
- 认证：免认证（拿 refresh token 换 access，此时可能没 access token）；按 IP 限流防爆破
- 请求体：`RefreshRequest`
- 成功 200：`RefreshResponse`（新 access + 轮换后的新 refresh）
- 错误：
  | 场景 | 状态码 | detail |
  |---|---|---|
  | refresh token 无效/过期/已吊销 | 401 | invalid refresh token |
  | 并发竞争（被抢先轮换） | 401 | invalid refresh token（前端重试） |
  | 限流 | 429 | rate limit exceeded |
- 内部副作用：重放检测触发时吊销该用户全部 refresh token + 审计（对外仍 401）

### 6.3 POST /api/v1/auth/logout（新增）
- 认证：需 Bearer access token
- 请求体：`LogoutRequest`（带 `refresh_token`）
- 成功 200：`{"detail": "logged out"}`，吊销该 refresh token 行
- 错误：refresh token 无效 → 401（统一）；未认证 → 401

### 6.4 POST /api/v1/auth/logout-all（新增）
- 认证：需 Bearer access token
- 成功 200：`{"detail": "all sessions logged out"}`，吊销该用户全部 active refresh token
- 错误：未认证 → 401

### 6.5 审计新增动作
- `refresh` 成功（detail: success=true）
- `refresh` 失败（detail: success=false，reason 不含具体原因防枚举）
- `refresh_reuse`（重放检测安全事件，detail: target_user_id）
- `logout`（单设备）
- `logout_all`（全设备）

## 7. 分层与文件落点

| 层 | 文件 | 职责 |
|---|---|---|
| 配置 | `src/core/config.py` | `APP_VERSION=v0.4.1`；新增 `REFRESH_TOKEN_EXPIRE_DAYS=7` |
| 安全 | `src/core/security.py` | 新增 `generate_refresh_token()` / `hash_token()`（不依赖 JWT） |
| ORM | `src/models/refresh_token.py`（新） | `RefreshToken` 模型 |
| ORM | `src/models/__init__.py` | 增 import 触发注册 |
| 迁移 | `migrations/versions/xxxx_create_refresh_tokens.py`（新） | 建表 + 索引（autogenerate） |
| 契约 | `src/schemas/user.py` | `Token` 加 `refresh_token`；新增 `RefreshRequest`/`RefreshResponse`/`LogoutRequest` |
| 异常 | `src/core/exceptions.py` | 新增 `InvalidRefreshToken`(401) |
| 业务 | `src/services/refresh_service.py`（新） | `issue_refresh` / `rotate` / `revoke` / `revoke_all`，含重放检测与乐观锁 |
| 业务 | `src/services/auth_service.py` | `issue_token` 改：签发并落库 refresh token，返回到 Token |
| 路由 | `src/routers/auth.py` | 新增 `/refresh` `/logout` `/logout-all`；login 已返回新 Token |
| 测试 | `tests/test_refresh_api.py`（新） | T52~T60 |
| 测试 | `tests/test_refresh_concurrency.py`（新） | T60 并发竞争（用线程/任务并发调 refresh） |

## 8. 验收标准（测试矩阵 T52~T60）

> 全部无需 torch，绿门禁。

- [ ] T52：login 响应含 `refresh_token` 字段，且非空；`access_token` 仍正常（回归不破坏）
- [ ] T53：用合法 refresh_token 调 `/refresh` → 200，返回新 access_token + 新 refresh_token；**新 refresh_token ≠ 旧的**（轮换生效）
- [ ] T54：旧 refresh_token 用一次后失效：同一 token 第二次调 `/refresh` → 401
- [ ] T55：无效 refresh_token（乱码/空/已过期）→ 401 `invalid refresh token`，且不区分原因（防枚举）
- [ ] T56：重放检测：用已被轮换作废的 refresh_token → 401，且该用户所有 refresh token 被吊销（全量），audit_logs 有 `refresh_reuse` 记录
- [ ] T57：`/logout` 吊销指定 refresh_token：该 token 再用 → 401；该用户其他 refresh_token 仍有效（单设备登出不影响其他设备）
- [ ] T58：`/logout-all` 吊销该用户全部 refresh token：所有 token 再用 → 401
- [ ] T59：`/refresh` 受限流约束（超限 → 429）
- [ ] T60：并发刷新竞争：两个并发请求用同一 refresh_token → 恰好一个 200、一个 401，**不产生两个有效新 token**（验证 DB 中该用户只有一个 active 行来自本次刷新）
- [ ] 回归：T5（login returns access_token）、T44（login 审计）等既有测试不挂

## 9. 配置新增

| 配置 | 默认 | 说明 |
|---|---|---|
| `REFRESH_TOKEN_EXPIRE_DAYS` | 7 | refresh token 有效期（天） |
| `APP_VERSION` | → v0.4.1 | 版本号 |

> 复用已有 `RATE_LIMIT_PER_MINUTE` 对 `/refresh` 按 IP 限流（防爆破），不新增配置。

