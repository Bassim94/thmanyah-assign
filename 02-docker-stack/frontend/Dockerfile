FROM nginx:1.30.9-alpine
COPY nginx.conf /etc/nginx/nginx.conf
# Created first, because --chmod would also apply to a new folder and lock it.
RUN mkdir /srv/www
COPY --chmod=0644 index.html app.js style.css /srv/www/
RUN nginx -t
USER nginx
EXPOSE 8080
ENTRYPOINT []
CMD ["nginx"]
