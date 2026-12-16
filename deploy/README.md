# 部署投稿服务

服务器只需要 Node 22+ 和 ffprobe，不需要在服务器上安装依赖或编译：服务端在本地打包成单个文件 `server/dist/miku-submit.mjs`，直接上传即可。

```sh
# 本地
npm run build && rsync -az --delete dist/ 服务器:/var/www/miku/ && scp server/dist/miku-submit.mjs 服务器:/tmp/

# 服务器
sudo useradd --system --home /var/lib/miku-submit miku 2>/dev/null; sudo install -d -o miku -g miku /var/lib/miku-submit /opt/miku-submit
sudo install -m 644 /tmp/miku-submit.mjs /opt/miku-submit/
sudo cp miku-submit.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now miku-submit
# nginx-miku-headers.conf 放到 /etc/nginx/snippets/miku-headers.conf；把 nginx-miku-submit.conf 加进站点的 443 server 块，
# 站点里其他带 add_header 的 location 也 include 这个 snippet，然后：
sudo chmod o+x /var/lib/miku-submit && sudo nginx -t && sudo systemctl reload nginx
# 设置管理员密码：
sudo -u miku MIKU_DATA=/var/lib/miku-submit node /opt/miku-submit/miku-submit.mjs setup-token   # 打开 /review.html#setup=<输出>
```

nginx 需要能读取 `/var/lib/miku-submit/public`。服务以 miku 用户运行，并在 systemd 沙箱里只允许写数据目录。
