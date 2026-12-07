# 我的浏览器

一个使用 Python 和 PySide6 编写的 Windows 桌面浏览器，包含标签页、地址栏、搜索、浏览历史和独立主页。

## 运行

需要安装 Python 3。打开命令提示符，在项目目录执行：

python -m pip install -r requirements.txt
python browser.py

## 主页和浏览记录

`home.html` 是独立主页文件。浏览器应用运行时会启动仅监听本机的同步服务，让主页和应用共用 `userdata/history.json`。直接打开 HTML 时，浏览器可能需要允许本地页面访问 `127.0.0.1:18765`；应用未运行或服务不可用时，搜索仍可使用，但主页无法同步浏览记录。

浏览记录和浏览器配置保存在 `userdata/`。

## 依赖

依赖列表见 `requirements.txt`。

# MyBrowser

A Windows desktop browser built with Python and PySide6, featuring tabs, an address bar, search functionality, browsing history, and a standalone homepage.

## Running

Python 3 is required. Open the command prompt and execute the following in the project directory:

python -m pip install -r requirements.txt
python browser.py

## Homepage and Browsing History

home.html serves as the standalone homepage file. When the browser application runs, it starts a local synchronization service that allows the homepage and the application to share 
userdata/history.json. If you open the HTML file directly, your browser may need permission to access 127.0.0.1:18765. If the application is not running or the service is unavailable, 
search functionality will still work, but the homepage will not be able to synchronize browsing history.

## Dependencies

See requirements.txt for the list of dependencies.