FROM nginxinc/nginx-unprivileged:alpine
COPY security-headers.conf proxy-backend.conf /etc/nginx/snippets/
COPY 00-rate-limit.conf /etc/nginx/conf.d/00-rate-limit.conf
COPY nginx.conf /etc/nginx/conf.d/default.conf
# The image's entrypoint runs every executable script in this folder at start
COPY --chmod=755 40-celeste-frame.sh /docker-entrypoint.d/
