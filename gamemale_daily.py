import requests
import re
import ddddocr
from bs4 import BeautifulSoup
import json
import time
import random
import os
import smtplib
import sys
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# --- 新增：用于全局请求重试 ---
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def mask_username(name):
    """日志/报告脱敏用户名"""
    if not name:
        return "***"
    s = str(name).strip()
    if len(s) <= 2:
        return "**"
    if len(s) <= 4:
        return s[0] + "***"
    return f"{s[0]}***{s[-1]}"


# ========================== 配置加载 ==========================
def load_config():
    config_json_str = os.environ.get("APP_CONFIG_JSON")
    if config_json_str:
        print("::notice::从环境变量 APP_CONFIG_JSON 加载配置。")
        try:
            config = json.loads(config_json_str)
        except json.JSONDecodeError:
            print("::error::环境变量 APP_CONFIG_JSON 的值不是有效的 JSON。")
            sys.exit(1)
    else:
        if os.path.exists("config_gm.json"):
            print("::notice::从本地 config_gm.json 文件加载配置。")
            with open("config_gm.json", "r", encoding="utf-8") as f:
                try:
                    config = json.load(f)
                except json.JSONDecodeError:
                    print("::error::本地 config_gm.json 文件格式无效。")
                    sys.exit(1)
        else:
            print("::error::错误：未找到配置。请设置 APP_CONFIG_JSON 环境变量或创建 config_gm.json 文件。")
            sys.exit(1)

    gm_config = config.get("gamemale")
    if gm_config is None:
        print("::error::配置缺少 gamemale 字段")
        sys.exit(1)
    if not isinstance(gm_config, list):
        config["gamemale"] = [gm_config]
    for acc in config["gamemale"]:
        acc.setdefault("auto_exchange_enabled", True)
        acc.setdefault("questionid", "0")
        acc.setdefault("answer", "")
        if not acc.get("username") and not acc.get("cookie"):
            print("::error::每个账号必须提供 username 或 cookie")
            sys.exit(1)
    return config


# ========================== 通知函数 ==========================
def send_notification(config, message):
    notification_config = config.get("notification", {})
    if not notification_config.get("enabled", False):
        print(message)
        return

    notification_type = notification_config.get("type", "console")

    try:
        if notification_type == "telegram":
            telegram_config = notification_config.get("telegram", {})
            bot_token = telegram_config.get("bot_token")
            chat_id = telegram_config.get("chat_id")
            if bot_token and chat_id:
                telegram_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
                payload = {"chat_id": chat_id, "text": message, "parse_mode": "HTML"}
                requests.post(telegram_url, json=payload, timeout=10)
                print("Telegram通知发送成功")
            else:
                print(message)
        elif notification_type == "wechat":
            wechat_config = notification_config.get("wechat", {})
            webhook = wechat_config.get("webhook")
            if webhook:
                payload = {"msgtype": "text", "text": {"content": message}}
                requests.post(webhook, json=payload, timeout=10)
                print("企业微信通知发送成功")
            else:
                print(message)
        elif notification_type == "email":
            email_config = notification_config.get("email", {})
            if all(k in email_config for k in ["smtp_server", "username", "password", "from", "to"]):
                msg = MIMEMultipart()
                msg['From'] = email_config["from"]
                msg['To'] = email_config["to"]
                msg['Subject'] = "Gamemale 多账号每日任务汇总"
                text_content = re.sub(r'[🎉📊🎰📈📋•✅❌ℹ️]', '', message)
                msg.attach(MIMEText(text_content, 'plain', 'utf-8'))

                server = smtplib.SMTP(email_config["smtp_server"], email_config.get("smtp_port", 587))
                server.starttls()
                server.login(email_config["username"], email_config["password"])
                server.sendmail(email_config["from"], email_config["to"], msg.as_string())
                server.quit()
                print("邮箱通知发送成功")
            else:
                print(message)
        else:
            print(message)
    except Exception as e:
        print(f"发送通知时出错: {e}")
        print(message)


# ========================== 日志互动（独立函数） ==========================
def interact_with_blogs_regex(session, target_interactions=10, max_pages_to_scan=10):
    print("::group::任务: 开始与日志互动 (目标: 10次成功)")

    successful_user_ids = set()
    processed_user_ids = set()
    processed_blog_urls = set()
    consecutive_skips = 0

    page_num = 1
    while len(successful_user_ids) < target_interactions and page_num <= max_pages_to_scan:
        print(f"🔄 正在扫描第 {page_num}/{max_pages_to_scan} 页以寻找新日志...")

        try:
            base_blog_list_url = 'https://www.gamemale.com/home.php?mod=space&do=blog&view=all'
            current_url = f"{base_blog_list_url}&page={page_num}"
            response = session.get(current_url)
            response.raise_for_status()

            href_matches = re.findall(r'href="([^"]*blog-\d+-\d+\.html[^"]*)"', response.text)
            if not href_matches:
                print("⏹️ 在当前页未找到任何日志链接，停止扫描。")
                break

            new_blogs_found_on_page = 0
            for href in href_matches:
                full_url = href if href.startswith('http') else "https://www.gamemale.com/" + href
                if full_url in processed_blog_urls:
                    continue

                new_blogs_found_on_page += 1
                processed_blog_urls.add(full_url)

                try:
                    print(f"  -> 正在处理新日志... (当前成功: {len(successful_user_ids)}/{target_interactions})")
                    uid_match = re.search(r'blog-(\d+)-', full_url)
                    if not uid_match:
                        print("    -> ✗ 无法从URL中解析UID，跳过。")
                        consecutive_skips += 1
                        if consecutive_skips >= 5:
                            print("⚠️ 连续跳过已达5次，认为已执行过，停止互动。")
                            break
                        continue

                    uid = uid_match.group(1)
                    processed_user_ids.add(uid)

                    page_response = session.get(full_url)
                    page_response.raise_for_status()
                    page_text = page_response.text

                    if "您不能访问当前内容" in page_text or "指定的主题不存在或已被删除或正在被审核" in page_text:
                        print(f"    -> ✗ 无法访问：日志有隐私设置或已删除。 (作者UID: {uid})")
                        consecutive_skips += 1
                        if consecutive_skips >= 5:
                            print("⚠️ 连续跳过已达5次，认为已执行过，停止互动。")
                            break
                        continue

                    shock_button = BeautifulSoup(page_text, 'html.parser').select_one('a[id*="click_blogid_"][id$="_1"]')
                    if not shock_button:
                        print(f"    -> ℹ️ 已表过态或页面结构不同，跳过。 (作者UID: {uid})")
                        consecutive_skips += 1
                        if consecutive_skips >= 5:
                            print("⚠️ 连续跳过已达5次，认为已执行过，停止互动。")
                            break
                        continue

                    click_url_raw = shock_button.get('href')
                    click_url = (click_url_raw.replace('&', '&') + '&inajax=1') if '&inajax=1' not in click_url_raw else click_url_raw.replace('&', '&')
                    if not click_url.startswith('http'):
                        click_url = "https://www.gamemale.com/" + click_url.lstrip('/')

                    ajax_headers = {'Referer': full_url, 'X-Requested-With': 'XMLHttpRequest'}
                    click_response = session.get(click_url, headers=ajax_headers)
                    response_text = click_response.text.strip()

                    if 'succeed' in response_text or '表态成功' in response_text:
                        print(f"    -> ✅ 成功点击震惊! (作者UID: {uid})")
                        successful_user_ids.add(uid)
                        consecutive_skips = 0
                    elif '您已表过态' in response_text:
                        print(f"    -> ℹ️ 您已对该日志表过态，跳过。 (作者UID: {uid})")
                        consecutive_skips += 1
                        if consecutive_skips >= 5:
                            print("⚠️ 连续跳过已达5次，认为已执行过，停止互动。")
                            break
                    else:
                        print(f"    -> ❓ 响应内容未知，跳过。 (作者UID: {uid})")
                        consecutive_skips += 1
                        if consecutive_skips >= 5:
                            print("⚠️ 连续跳过已达5次，认为已执行过，停止互动。")
                            break

                    time.sleep(random.uniform(2, 5))

                    if len(successful_user_ids) >= target_interactions:
                        print(f"🎉 已完成 {target_interactions} 次成功互动目标！")
                        break

                except Exception as e:
                    print(f"    -> ✗ 处理日志 {full_url} 时出错: {e}")
                    consecutive_skips += 1
                    if consecutive_skips >= 5:
                        print("⚠️ 连续跳过已达5次，认为已执行过，停止互动。")
                        break

            if consecutive_skips >= 5:
                print("⏹️ 因连续跳过次数过多，提前终止互动。")
                break

            if len(successful_user_ids) >= target_interactions:
                break

            if new_blogs_found_on_page == 0:
                print("⏹️ 当前页所有日志均已处理过，停止扫描。")
                break

        except Exception as e:
            print(f"❌ 抓取第 {page_num} 页日志列表时出错: {e}")
            break

        page_num += 1

    if page_num > max_pages_to_scan:
        print(f"⚠️ 已扫描达到最大页数 ({max_pages_to_scan}页)，但未完成目标。")

    print(f"日志互动完成。成功互动 {len(successful_user_ids)} 次，共处理 {len(processed_user_ids)} 个不同作者的日志。")
    print("::endgroup::")
    return list(successful_user_ids), list(processed_user_ids)


# ========================== 核心自动化类（单个账号） ==========================
class GamemaleAutomation:
    def __init__(self, account_config, global_config):
        self.account_config = account_config
        self.global_config = global_config
        self.session = requests.Session()
        self.formhash = None
        self.is_logged_in = False
        self.ocr = ddddocr.DdddOcr(show_ad=False)

        # --- 配置全局请求重试策略 ---
        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "POST"],
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Referer': 'https://www.gamemale.com/forum.php',
        })

    def _send_request(self, method, url, **kwargs):
        try:
            response = self.session.request(method, url, **kwargs)
            response.raise_for_status()
            return response
        except requests.RequestException as e:
            if e.response is not None:
                print(f"请求失败: {url}, 状态码: {e.response.status_code}")
            else:
                print(f"请求失败: {url}, 错误: {e}")
            raise

    # ---------- 登录相关 ----------
    def login(self):
        print("::group::登录流程")
        login_successful = False

        if self.account_config.get("cookie"):
            if self._login_with_cookie():
                print("✅ Cookie 登录成功")
                login_successful = True

        if not login_successful and self.account_config.get("username") and self.account_config.get("password"):
            print("⚠️ Cookie 登录失败，尝试密码登录（可能因验证码失败）...")
            if self._login_with_password():
                print("✅ 密码登录成功")
                login_successful = True

        if login_successful:
            self.is_logged_in = True
            self.get_and_store_formhash()
        else:
            print("❌ 登录失败")

        print("::endgroup::")
        return self.is_logged_in

    def _login_with_cookie(self):
        cookie_string = self.account_config.get("cookie")
        username = self.account_config.get("username")
        print(f"配置中的 username: '{mask_username(username)}'")

        if not cookie_string:
            print("ℹ️ 未提供 cookie，跳过 cookie 登录")
            return False

        for cookie in cookie_string.split(';'):
            cookie = cookie.strip()
            if '=' in cookie:
                name, value = cookie.split('=', 1)
                self.session.cookies.set(name.strip(), value.strip(), domain='.gamemale.com')

        try:
            test_url = 'https://www.gamemale.com/home.php?mod=space&do=profile'
            response = self.session.get(test_url, allow_redirects=False, timeout=10)
            print(f"Cookie 验证响应状态码: {response.status_code}")

            if response.status_code == 200:
                soup = BeautifulSoup(response.text, 'html.parser')
                title = soup.title.string if soup.title else ''
                print(f"页面标题: {title}")

                if 'challenges.cloudflare.com/turnstile' in response.text:
                    print("❌ 检测到 Turnstile 挑战，Cookie 中的 cf_clearance 无效或已过期")
                    return False

                if username and username in title:
                    print("✅ Cookie 验证通过（title 匹配）")
                    return True
                if '退出' in response.text:
                    print("✅ Cookie 验证通过（找到“退出”链接）")
                    return True
                if '个人资料' in response.text and '登录' not in response.text:
                    print("✅ Cookie 验证通过（个人资料页）")
                    return True

            print("⚠️ Cookie 验证失败")
            return False

        except requests.RequestException as e:
            print(f"::warning::Cookie 登录验证请求异常: {e}")
            return False
        except Exception as e:
            print(f"::warning::Cookie 登录验证过程中出现其他错误: {e}")
            return False

    def _login_with_password(self):
        username = self.account_config.get("username")
        password = self.account_config.get("password")
        if not all([username, password]):
            return False

        max_retries = 1
        for attempt in range(max_retries):
            print(f"\n尝试密码登录 ({attempt + 1}/{max_retries})...")
            try:
                loginhash, formhash, seccodehash, seccode_verify = self._get_login_parameters()
                if not all([loginhash, formhash, seccodehash, seccode_verify]):
                    raise ValueError("获取登录参数失败")

                login_url = f"https://www.gamemale.com/member.php?mod=logging&action=login&loginsubmit=yes&handlekey=login&loginhash={loginhash}&inajax=1"
                payload = {
                    'formhash': formhash,
                    'referer': 'https://www.gamemale.com/forum.php',
                    'loginfield': 'username',
                    'username': username,
                    'password': password,
                    'questionid': self.account_config.get("questionid", "0"),
                    'answer': self.account_config.get("answer", ""),
                    'seccodehash': seccodehash,
                    'seccodeverify': seccode_verify
                }

                login_response = self._send_request('POST', login_url, data=payload, headers={'X-Requested-With': 'XMLHttpRequest'})
                if 'succeed' in login_response.text or '欢迎您回来' in login_response.text:
                    return True
                else:
                    error_match = re.search(r'<!\[CDATA\[(.*?)(?:<script|\]\])', login_response.text)
                    raise ValueError(error_match.group(1).strip() if error_match else "未知登录错误")

            except Exception as e:
                print(f"登录尝试失败: {e}")
                if attempt < max_retries - 1:
                    time.sleep(random.uniform(2, 5))
        return False

    def _get_login_parameters(self):
        ajax_headers = {'X-Requested-With': 'XMLHttpRequest'}
        login_popup_url = 'https://www.gamemale.com/member.php?mod=logging&action=login&infloat=yes&handlekey=login&inajax=1'
        response = self._send_request('GET', login_popup_url, headers=ajax_headers)

        html_content_match = re.search(r'<!\[CDATA\[(.*)\]\]>', response.text, re.DOTALL)
        if not html_content_match:
            raise ValueError("无法从登录弹窗响应中提取HTML内容。")
        html_content = html_content_match.group(1)

        soup = BeautifulSoup(html_content, 'html.parser')

        action_tag = soup.find('form', {'name': 'login'})
        if not action_tag or not action_tag.has_attr('action'):
            raise ValueError("未找到登录表单的action URL。")
        action_url = action_tag['action']

        loginhash_match = re.search(r'loginhash=(\w+)', action_url)
        if not loginhash_match:
            raise ValueError("未找到loginhash。")
        loginhash = loginhash_match.group(1)

        formhash_tag = soup.find('input', {'name': 'formhash'})
        if not formhash_tag or not formhash_tag.has_attr('value'):
            raise ValueError("未找到formhash。")
        formhash = formhash_tag['value']

        seccodehash_match = re.search(r"updateseccode\('([a-zA-Z0-9]+)'", html_content)
        if not seccodehash_match:
            raise ValueError("未找到seccodehash。")
        seccodehash = seccodehash_match.group(1)

        js_url = f"https://www.gamemale.com/misc.php?mod=seccode&action=update&idhash={seccodehash}&inajax=1"
        js_response = self._send_request('GET', js_url, headers=ajax_headers)
        img_path_match = re.search(r'src="([^"]+mod=seccode[^"]+)"', js_response.text)
        if not img_path_match:
            raise ValueError("无法解析验证码URL。")

        img_path = img_path_match.group(1).replace('&', '&')
        img_url = "https://www.gamemale.com/" + img_path
        img_response = self._send_request('GET', img_url)

        seccode_verify = self._recognize_captcha_ddddocr(img_response.content)
        if not seccode_verify:
            raise ValueError("验证码识别失败")

        return loginhash, formhash, seccodehash, seccode_verify

    def _recognize_captcha_ddddocr(self, image_bytes):
        try:
            res = self.ocr.classification(image_bytes)
            print(f"ddddocr 识别结果: {res}")
            return res
        except Exception as e:
            print(f"::warning::ddddocr 识别验证码失败: {e}")
            return None

    def get_and_store_formhash(self):
        print("::group::获取全局 FormHash")
        try:
            home_url = 'https://www.gamemale.com/home.php?mod=spacecp'
            response = self._send_request('GET', home_url)
            formhash_match = re.search(r'formhash" value="([a-f0-9]+)"', response.text) or \
                             re.search(r'formhash=([a-f0-9]+)', response.text) or \
                             re.search(r'"formhash":"([a-f0-9]+)"', response.text)

            if formhash_match:
                self.formhash = formhash_match.group(1)
                print("✅ FormHash 获取成功")
                return True
            else:
                print("❌ FormHash 获取失败")
                return False
        except Exception as e:
            print(f"❌ FormHash 获取异常: {e}")
            return False
        finally:
            print("::endgroup::")

    # ---------- 任务方法 ----------
    def draw_and_guess(self):
        print("::group::你画我猜")
        try:
            if not self.formhash:
                print("❌ 缺少 formhash，无法出题")
                return False

            url = "https://www.gamemale.com/plugin.php?id=viewui_draw&mod=api&ac=adddraw"
            base64_img = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADklEQVR4AWL6////fwAAAAD//w7I1cwAAAAGSURBVAMACgUD/9k79a8AAAAASUVORK5CYII="

            data = {
                'title': '水果',
                'answer': '苹果',
                'pic': base64_img,
                'formhash': self.formhash
            }
            headers = {
                'x-requested-with': 'XMLHttpRequest',
                'origin': 'https://www.gamemale.com',
                'referer': 'https://www.gamemale.com/plugin.php?id=viewui_draw'
            }

            response = self._send_request('POST', url, data=data, headers=headers)
            try:
                res_json = response.json()
                msg = res_json.get("message", response.text[:20])
            except:
                msg = response.text[:20]

            print(f"你画我猜返回: {msg}")

            if "成功" in msg or "succeed" in msg or "额度已满" in msg or "上限" in msg or "用完" in msg:
                print(f"你画我猜结果: 任务完成（{msg}）")
                return True
            else:
                print(f"你画我猜结果: 失败 - {msg}")
                return False
        except Exception as e:
            print(f"❌ 你画我猜异常: {e}")
            return False
        finally:
            print("::endgroup::")

    def quick_daily_sign(self):
        print("::group::快速签到")
        try:
            if not self.formhash: return False
            url = f"https://www.gamemale.com/k_misign-sign.html?operation=qiandao&format=button&formhash={self.formhash}"
            response = self._send_request('GET', url, headers={'X-Requested-With': 'XMLHttpRequest'})
            text = response.text
            if 'succeed' in text or '签到成功' in text:
                print("✅ 签到成功")
                return True
            if '已签' in text:
                print("ℹ️ 今日已签到")
                return True
            print(f"⚠ 签到状态未知")
            return False
        except Exception as e:
            print(f"❌ 签到失败: {e}")
            return False
        finally:
            print("::endgroup::")

    def quick_daily_lottery(self):
        print("::group::快速抽奖")
        try:
            if not self.formhash: return False
            url = f"https://www.gamemale.com/plugin.php?id=it618_award:ajax&ac=getaward&formhash={self.formhash}&_={int(time.time() * 1000)}"
            response = self._send_request('GET', url, headers={'X-Requested-With': 'XMLHttpRequest'})

            try:
                res_json = response.json()
                tip_name = res_json.get("tipname")
                tip_value = res_json.get("tipvalue", "")

                if tip_name == "ok":
                    clean_tip_value = re.sub(r'<.*?>', '', tip_value).strip()
                    print(f"🎉 抽奖成功: {clean_tip_value}")
                    return True
                elif not tip_name:
                    print("ℹ️ 今日已抽奖")
                    return True
                else:
                    print(f"❓ 抽奖返回非预期结果: {tip_name} - {tip_value}")
                    return False
            except (ValueError, json.JSONDecodeError):
                print(f"❓ 抽奖结果未知，无法解析响应: {response.text[:100]}")
                return False

        except Exception as e:
            print(f"❌ 抽奖失败: {e}")
            return False
        finally:
            print("::endgroup::")

    def quick_visit_spaces(self, user_ids):
        if not user_ids: return True
        print("::group::空间访问")
        success = 0
        for uid in user_ids:
            try:
                url = f"https://www.gamemale.com/space-uid-{uid}.html"
                if self.session.head(url, allow_redirects=True).status_code == 200:
                    success += 1
                time.sleep(1)
            except: pass
        print(f"  ✅ 空间访问: {success}/{len(user_ids)} 成功")
        print("::endgroup::")
        return success > 0

    def quick_poke_users(self, user_ids):
        if not user_ids: return True
        print("::group::打招呼")
        success_count = 0
        for uid in user_ids:
            try:
                print(f"--- 正在对 UID: {uid} 打招呼 ---")
                get_url = f"https://www.gamemale.com/home.php?mod=spacecp&ac=poke&op=send&uid={uid}&inajax=1"
                headers = {'X-Requested-With': 'XMLHttpRequest'}
                response = self._send_request('GET', get_url, headers=headers)

                if '今天您已经打过招呼了' in response.text:
                    print(f"ℹ️ 今天已对 UID: {uid} 打过招呼")
                    success_count += 1
                    continue

                content_match = re.search(r'<!\[CDATA\[(.*)\]\]>', response.text, re.DOTALL)
                if not content_match:
                    raise ValueError("无法从响应中提取弹窗内容")

                soup = BeautifulSoup(content_match.group(1), 'html.parser')
                form = soup.find('form', id=f'pokeform_{uid}')
                if not form:
                    raise ValueError("未找到打招呼表单")

                action_url_raw = form['action']
                action_url = action_url_raw.replace('&', '&')
                if not action_url.startswith('http'):
                    action_url = f"https://www.gamemale.com/{action_url.lstrip('/')}"

                formhash = form.find('input', {'name': 'formhash'})['value']

                payload = {
                    'formhash': formhash,
                    'handlekey': f'a_poke_{uid}',
                    'pokeuid': uid,
                    'pokesubmit': 'true',
                    'iconid': '3',
                    'note': '',
                }

                final_headers = self.session.headers.copy()
                final_headers.update({
                    'X-Requested-With': 'XMLHttpRequest',
                    'Referer': f'https://www.gamemale.com/space-uid-{uid}.html'
                })

                post_response = self._send_request('POST', action_url, data=payload, headers=final_headers)

                if '已发送' in post_response.text and '下次访问时会收到通知' in post_response.text:
                    print(f"✅ 对 UID: {uid} 打招呼成功！")
                    success_count += 1
                else:
                    print(f"❌ 对 UID: {uid} 打招呼失败")
            except Exception as e:
                print(f"❌ 对 UID: {uid} 打招呼时发生异常: {e}")
            finally:
                time.sleep(random.uniform(2, 4))

        print(f"📊 打招呼完成: {success_count}/{len(user_ids)} 成功")
        print("::endgroup::")
        return success_count > 0

    def _get_credits(self):
        credit_page_url = 'https://www.gamemale.com/home.php?mod=spacecp&ac=credit&op=base'
        response = self._send_request('GET', credit_page_url)
        soup = BeautifulSoup(response.text, 'html.parser')

        credits_data = {}
        credit_list_items = soup.select('ul.creditl li')
        for item in credit_list_items:
            text = item.get_text(" ", strip=True)
            match = re.match(r'(.+?):\s*([\d,]+\s*\S+)', text)
            if match:
                name, value = match.groups()
                credits_data[name.strip()] = value.strip()
        return credits_data, credit_page_url

    def get_user_credits_and_exchange(self):
        print("::group::获取积分并检查兑换")
        exchange_status = None

        try:
            credits_data, credit_page_url = self._get_credits()
            print("积分获取成功:", credits_data)

            if not self.account_config.get("auto_exchange_enabled", True):
                print("ℹ️ 自动兑换功能已禁用，跳过。")
                return credits_data, None

            blood_value_str = credits_data.get("血液", "0 滴").split()[0]
            blood_value = int(blood_value_str)

            if blood_value > 34:
                password = self.account_config.get("password")
                if not password:
                    print(f"ℹ️ 检测到血液 ({blood_value}) > 34，但未配置密码，无法执行兑换。")
                    return credits_data, None

                print(f"检测到血液 ({blood_value}) > 34，尝试兑换1旅程...")
                exchange_status = False

                payload = {
                    'formhash': self.formhash,
                    'exchangeamount': '1',
                    'fromcredits': '3',
                    'tocredits': '1',
                    'exchangesubmit': 'true',
                    'password': password
                }
                exchange_url = 'https://www.gamemale.com/home.php?mod=spacecp&ac=credit&op=exchange&handlekey=credit&inajax=1'
                headers = {'X-Requested-With': 'XMLHttpRequest', 'Referer': credit_page_url}

                post_response = self._send_request('POST', exchange_url, data=payload, headers=headers)

                if '积分操作成功' in post_response.text:
                    print("✅ 血液兑换旅程成功！")
                    exchange_status = True
                    credits_data, _ = self._get_credits()
                    print("刷新后积分:", credits_data)
                else:
                    error_msg_match = re.search(r"errorhandle_credit\('([^']+)'", post_response.text)
                    if error_msg_match:
                        error_text = error_msg_match.group(1)
                    else:
                        error_text = post_response.text.strip()
                    print(f"❌ 血液兑换失败: {error_text}")

            else:
                print(f"血液 ({blood_value}) 不足34，不执行兑换。")

        except Exception as e:
            print(f"❌ 获取积分或执行兑换时出错: {e}")
        finally:
            print("::endgroup::")

        return credits_data, exchange_status

    def get_daily_task_summary(self):
        print("::group::获取任务总次数统计")
        task_data = []
        try:
            rewards_url = 'https://www.gamemale.com/home.php?mod=spacecp&ac=credit&op=log&suboperation=creditrulelog'
            response = self._send_request('GET', rewards_url)

            soup = BeautifulSoup(response.text, 'html.parser')
            table = soup.find('table', class_='dt')
            if not table:
                print("未找到任务统计表格")
                return task_data

            print("任务总次数:")
            for row in table.find_all('tr')[1:]:
                columns = row.find_all('td')
                if len(columns) >= 3:
                    task_name = columns[0].get_text(strip=True)
                    total_count = columns[1].get_text(strip=True)
                    last_reward_time = columns[-1].get_text(strip=True)
                    task_data.append({
                        "name": task_name,
                        "count": total_count,
                        "time": last_reward_time
                    })
                    print(f"  - {task_name}: {total_count} 次 (最后: {last_reward_time})")

        except Exception as e:
            print(f"获取任务总次数时出错: {e}")
        finally:
            print("::endgroup::")
        return task_data

    def generate_detailed_report(self, task_results, user_credits=None, task_summary_data=None):
        message = ""
        if user_credits:
            message += "💳 当前积分:\n"
            for name, value in user_credits.items():
                message += f"  • {name}: {value}\n"
            message += "\n"

        success_count = sum(1 for result in task_results.values() if result is True)
        total_count = len(task_results)
        message += f"📊 任务执行概况: {success_count}/{total_count} 成功\n\n"

        message += "📋 任务详情:\n"
        status_map = {True: "✅", False: "❌", None: "⏸️"}
        sorted_tasks = sorted(task_results.items(), key=lambda item: item[0] == "血液兑换")
        for task_name, result in sorted_tasks:
            status = status_map.get(result, "❓")
            message += f"  • {task_name}: {status}\n"
        message += "\n"

        if task_summary_data:
            message += "📈 任务总次数统计:\n"
            for task in task_summary_data:
                message += f"  • {task['name']}: {task['count']} 次 (最后: {task['time']})\n"
            message += "\n"

        return message

    def execute_all_tasks(self):
        if not self.is_logged_in:
            print("❌ 未登录，无法执行任务")
            return None

        if not self.formhash:
            print("⚠ 未能获取到有效的 formhash，任务可能失败")

        print("::group::开始执行任务")
        task_results = {}

        tasks = [
            ("签到", self.quick_daily_sign),
            ("抽奖", self.quick_daily_lottery),
            ("你画我猜", self.draw_and_guess),
        ]
        for name, func in tasks:
            print(f"🔄 执行任务: {name}")
            task_results[name] = func()
            time.sleep(random.uniform(1, 2))

        print("🔄 执行任务: 震惊互动")
        successful_uids, processed_uids = interact_with_blogs_regex(self.session, 10)
        task_results["震惊互动"] = len(successful_uids) > 0

        space_uids = [730713, 723385, 694610]
        poke_uids = [730713, 736209, 736635]

        print("🔄 执行任务: 空间访问")
        task_results["空间访问"] = self.quick_visit_spaces(space_uids)

        print("🔄 执行任务: 打招呼")
        task_results["打招呼"] = self.quick_poke_users(poke_uids)

        print("🔄 收集统计信息")
        user_credits, exchange_result = self.get_user_credits_and_exchange()
        if exchange_result is not None:
            task_results["血液兑换"] = exchange_result

        task_summary_data = self.get_daily_task_summary()

        report_message = self.generate_detailed_report(
            task_results,
            user_credits=user_credits,
            task_summary_data=task_summary_data
        )

        success_count = sum(1 for result in task_results.values() if result is True)
        total_count = len(task_results)
        print(f"📊 任务完成: {success_count}/{total_count} 成功")
        print("::endgroup::")

        return report_message


# ========================== 主程序 ==========================
def main():
    try:
        config = load_config()
        accounts = config["gamemale"]
        all_reports = []

        for idx, acc in enumerate(accounts):
            raw_username = acc.get("username")
            account_name = raw_username if raw_username else f"账号{idx+1}"
            account_display = mask_username(raw_username) if raw_username else f"账号{idx+1}"

            print(f"\n{'='*60}")
            print(f"🔄 开始处理账号 {idx+1}/{len(accounts)}: {account_display}")
            print('='*60)

            client = GamemaleAutomation(acc, config)
            if not client.login():
                print(f"❌ 账号 {account_display} 登录失败，跳过")
                all_reports.append(f"❌ 账号 {account_display} 登录失败")
                continue

            report = client.execute_all_tasks()
            if report:
                header = f"👤 账号: {account_display}\n" + "-"*40 + "\n"
                all_reports.append(header + report)
            else:
                all_reports.append(f"❌ 账号 {account_display} 执行失败或无报告")

            if idx < len(accounts) - 1:
                print(f"⏳ 等待 10 秒后继续下一个账号...")
                time.sleep(10)

        if all_reports:
            merged_report = "\n\n" + "="*60 + "\n" + "\n\n".join(all_reports)
            print("\n📋 所有账号任务完成！")
            send_notification(config, merged_report)
        else:
            print("⚠ 没有生成任何报告")
            send_notification(config, "所有账号执行均失败或无报告")

    except Exception as e:
        error_message = f"❌ 脚本执行失败: {e}"
        print(error_message)
        try:
            send_notification(config, error_message)
        except:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()