FROM node:22-alpine AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
ENV PORT=80 ATLAS_API_UPSTREAM=api:8000 ATLAS_CORRIDOR_UPSTREAM=http://corridor:8765 \
    ATLAS_TILE_CACHE_SIZE=2g NGINX_ENVSUBST_FILTER="^(PORT|ATLAS_API_UPSTREAM|ATLAS_CORRIDOR_UPSTREAM|ATLAS_TILE_CACHE_SIZE)$"
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 80
