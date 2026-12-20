# 03 API 契约 v0.1.0

> 版本：v0.1.0  
> 状态：契约草案，待评审定版  
> 基础路径：`/api/v1`，除 `/api/health` 外均需认证。  
> 统一错误格式（v0.1.0）：
>
> ```json
> {
>   "detail": "错误描述"
> }
> ```
>
> v0.1.0 错误响应仅返回 `detail`；结构化错误码 `code` 在 v0.4.0 引入错误码规范后补齐，届时保持向后兼容。

## 1. 健康检查

### GET /api/health

- **认证**：免认证
- **功能**：探活，执行 `SELECT 1`
- **成功响应 200**：

```json
{
  "status": "ok",
  "db": "ok",
  "version": "v0.1.0"
}
```

- **失败响应 503**（数据库不可达）：

```json
{
  "status": "degraded",
  "db": "down",
  "version": "v0.1.0"
}
```

- **契约承诺**：响应时间小于 500ms；不泄露堆栈信息。

## 2. 认证

### POST /api/v1/auth/register

- **认证**：免认证
- **请求体**：

```json
{
  "username": "alice",
  "email": "alice@example.com",
  "password": "Passw0rd!"
}
```

- **字段校验**（pydantic）：

| 字段 | 规则 |
|---|---|
| username | 3~50 字符，仅字母、数字、下划线 |
| email | 合法邮箱格式 |
| password | 8~128 字符 |

- **成功响应 201**：

```json
{
  "id": 1,
  "username": "alice",
  "email": "alice@example.com",
  "created_at": "2026-12-20T00:00:00Z"
}
```

- **错误响应**：

| 场景 | 状态码 | detail |
|---|---|---|
| username 已存在 | 409 | username already taken |
| email 已存在 | 409 | email already registered |
| 参数校验失败 | 422 | 由 pydantic 生成 |

- **契约承诺**：响应体**绝不包含** `password_hash`（有测试锁定）。

### POST /api/v1/auth/login

- **认证**：免认证
- **请求体**：

```json
{
  "username": "alice",
  "password": "Passw0rd!"
}
```

- **成功响应 200**：

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "expires_in": 3600
}
```

- **错误响应**：

| 场景 | 状态码 | detail |
|---|---|---|
| 用户名或密码错误 | 401 | invalid credentials |
| 账号被禁用 | 403 | account disabled |

- **契约承诺**：
  1. access_token 有效期 1 小时（可通过环境变量 `ACCESS_TOKEN_EXPIRE_MINUTES` 配置）。
  2. 用户名或密码错误时**不区分**是哪一个错误，防止用户名枚举。

### GET /api/v1/auth/me

- **认证**：需 Bearer token
- **功能**：获取当前登录用户信息
- **成功响应 200**：与 register 成功响应体结构相同（不含 `password_hash`）
- **错误响应**：

| 场景 | 状态码 | detail |
|---|---|---|
| 未携带 token / token 无效 / token 过期 | 401 | not authenticated |

## 3. 认证方式

所有需认证的接口在请求头携带：

```
Authorization: Bearer <access_token>
```

未认证统一返回 401：

```json
{
  "detail": "not authenticated"
}
```

## 4. 测试承诺矩阵

契约文档承诺的每个行为，都必须有对应的测试用例覆盖：

| 编号 | 契约承诺 | 测试用例名 |
|---|---|---|
| T1 | /health 免认证、探库成功返回 200 | test_health_ok_without_auth |
| T2 | /health 数据库失败返回 503 | test_health_db_down_returns_503 |
| T3 | 注册成功响应不包含 password_hash | test_register_response_excludes_password_hash |
| T4 | 重复 username 注册返回 409 | test_register_duplicate_username_409 |
| T5 | 重复 email 注册返回 409 | test_register_duplicate_email_409 |
| T6 | 登录成功返回 access_token | test_login_returns_token |
| T7 | 错误密码返回 401 且不泄露用户是否存在 | test_login_wrong_password_401_no_enumeration |
| T8 | 被禁用账号登录返回 403 | test_login_disabled_account_403 |
| T9 | /me 携带有效 token 返回用户信息 | test_me_with_valid_token |
| T10 | /me 未携带 token 返回 401 | test_me_without_token_401 |
| T11 | 密码以 bcrypt 哈希存储，非明文 | test_password_is_bcrypt_hashed |