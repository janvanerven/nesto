FROM nginxinc/nginx-unprivileged:alpine
COPY security-headers.conf proxy-backend.conf /etc/nginx/snippets/
COPY 00-rate-limit.conf /etc/nginx/conf.d/00-rate-limit.conf
COPY page-policy.conf /etc/nginx/conf.d/01-page-policy.conf
COPY nginx.conf /etc/nginx/conf.d/default.conf
