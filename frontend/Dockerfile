# 前端 Vue 3 生产构建与 Nginx 托管
FROM node:22-alpine AS build-stage
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY index.html vite.config.ts tsconfig.json ./
COPY public/ ./public/
COPY src/ ./src/
RUN npm run build

FROM nginx:alpine AS production-stage
COPY --from=build-stage /app/dist /usr/share/nginx/html
# Vue Router 使用 history 模式。深链接交给应用，丢失的资源仍返回 404。
RUN printf '%s\n' 'server {' \
    '    listen 80;' \
    '    root /usr/share/nginx/html;' \
    '    location = /index.html { add_header Cache-Control "no-cache"; }' \
    '    location /assets/ { try_files $uri =404; }' \
    '    location / { try_files $uri $uri/ /index.html; }' \
    '}' > /etc/nginx/conf.d/default.conf
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
