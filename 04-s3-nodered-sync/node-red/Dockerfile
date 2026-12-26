FROM nodered/node-red:5.0.12-24-minimal
USER root
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund --ignore-scripts
COPY --chmod=0644 plan.js s3-copy.js settings.js ./
RUN install -d -o node-red -g node-red /logs
USER node-red
WORKDIR /usr/src/node-red
ENTRYPOINT []
CMD ["node", "node_modules/node-red/red.js", "--userDir", "/data", "--settings", "/app/settings.js"]
