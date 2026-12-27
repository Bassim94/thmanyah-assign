# A small Linux computer with the VPN client and Ansible.
FROM alpine:3.25

RUN apk add --no-cache ansible-core openssh-client-default wireguard-tools

COPY start.sh /start.sh

# Files made on Windows can have Windows line endings. Linux needs its own.
RUN sed -i 's/\r$//' /start.sh

WORKDIR /ansible
CMD ["sh", "/start.sh"]