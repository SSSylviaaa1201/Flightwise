# 部署

## 本机 Docker Compose

根目录 `compose.yaml` 构建 MySQL、Profile、Dataset、Analytics 和 Frontend 五个镜像。前端通过 Nginx 转发到三个业务 API，本机入口默认绑定 `127.0.0.1:8080`。

新环境先用 `python scripts/configure_local.py` 生成私密配置，再执行 `docker compose up -d --build`。MySQL 初始化创建三个逻辑库和独立账号；命名数据卷保存数据库和上传文件。已有环境应保留原密码及数据卷。

## Kubernetes / Helm

Chart 位于 `deploy/helm/flightwise/`。需要可用的 Kubernetes 集群、持久存储和 Ingress Controller；镜像仓库可使用获授权的阿里云 ACR 或其他兼容 OCI 的仓库。

1. 从各服务 Dockerfile、`frontend/Dockerfile` 和 `deploy/mysql/Dockerfile` 构建并推送五个镜像。
2. 私下创建 `values.private.yaml`，设置镜像仓库、标签或 digest、存储类、域名、Ingress、TLS 和适合资源容量的限制。
3. 新集群中创建命名空间和 Secret。确认当前 kubectl context 指向自己的目标集群：

```bash
kubectl create namespace flightwise
kubectl -n flightwise create secret generic flightwise-secrets --from-env-file=.env
helm template flightwise deploy/helm/flightwise -n flightwise -f values.private.yaml
helm upgrade --install flightwise deploy/helm/flightwise -n flightwise -f values.private.yaml
kubectl -n flightwise get pods,deploy,svc,ingress,pvc
```

`existingSecret` 默认是 `flightwise-secrets`。私密 values、供应商密钥和 kubeconfig 不应提交。需要私有镜像时另行配置仓库授权和 `imagePullSecrets`。

Dataset 使用 ReadWriteOnce 上传卷，保持一个副本并关闭其 HPA；Chart 会检查此限制。其他 HPA 需要集群指标服务。默认资源配额并非低内存共享 ECS 的推荐配置，应按实际容量调整。单节点部署也不提供主机故障容错。

## 已有网站

本仓库不提供绑定旧服务器身份的自动重放脚本。更新现有部署时，应依据现场配置核对 Secret、镜像、PVC、备份、域名路径与同机应用。将源码推送到 GitHub 不会自动更新现有网站。
