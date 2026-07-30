# 智能视频审核 MVP 前端

React + Vite 实现的管理后台页面，默认通过 Vite proxy 连接本机 FastAPI `http://127.0.0.1:8000`。`src/services/mockApi.ts` 仅作为早期原型留存，不是当前默认数据源。

## 运行

```bash
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

如需临时代理到其他 API 地址，可在启动命令前设置 `VITE_API_PROXY_TARGET`，但固定开发环境默认使用 `http://127.0.0.1:8000`。

## 构建

```bash
npm run build
```

## 页面范围

- 视频审核列表
- 视频审核详情
- 历史违规知识库
- 系统配置
- 人工复核面板
