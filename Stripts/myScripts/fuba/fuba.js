/*
福利吧签到 for Quantumult X (优化版)
功能：自动签到、记录连续天数、获取积分、多域名自动切换、今日已签静默跳过
支持：BoxJs 配置
*/

const $ = new Env("福利吧签到");

// 配置项（从 BoxJs 读取并清理首尾空白）
let config = {
    domain: ($prefs.valueForKey("fuba_domain") || "www.wnflb2023.com").trim(),
    cookie: ($prefs.valueForKey("fuba_cookie") || "").trim(),
    username: ($prefs.valueForKey("fuba_username") || "").trim(),
    debug: $prefs.valueForKey("@fuba.debug_mode") === "true",
};

// 备选域名列表（已移除失效域名）
const backupDomains = [
    "www.wnflb2023.com",
    "www.wnflb00.com",
    "www.wnflb99.com"
];

// 主函数
!(async () => {
    try {
        $.log("🚀 福利吧签到脚本启动");

        // 检查今日是否已成功签到，已签则直接静默跳过（失败时不会记录今日日期，后续定时会自动重试）
        const today = new Date().toDateString();
        if ($prefs.valueForKey("fuba_last_sign_date") === today) {
            $.log("✅ 今日已成功签到，跳过本次定时执行");
            return;
        }

        if (!config.cookie) throw new Error("未配置 Cookie，请先在 BoxJs 中填写");

        // 1. 尝试签到（支持自动切换域名）
        const result = await trySignWithDomains();

        // 2. 更新本地统计并发送通知
        if (result.success) {
            updateLocalStats(result);
            sendNotification(result);
        }
    } catch (error) {
        const errMsg = error.message || String(error);
        $.log(`❌ 签到失败: ${errMsg}`);
        $.notify("福利吧签到", "❌ 签到失败", errMsg);
    } finally {
        $.done();
    }
})();

// 尝试多个域名签到
async function trySignWithDomains() {
    const domainsToTry = [config.domain, ...backupDomains.filter(d => d !== config.domain)];
    let lastError = null;

    for (let domain of domainsToTry) {
        $.log(`🌐 尝试域名: ${domain}`);
        try {
            const result = await performSign(domain);
            if (result.success) {
                if (config.domain !== domain) {
                    $.log(`✅ 域名 ${domain} 有效，自动更新配置`);
                    $prefs.setValueForKey(domain, "fuba_domain");
                    config.domain = domain;
                }
                return result;
            }
        } catch (e) {
            lastError = e;
            const errMsg = e.message || String(e);
            $.log(`❌ 域名 ${domain} 失败: ${errMsg}`);
            // 鉴权类错误换域名也无效，直接终止循环
            if (errMsg.includes("Cookie")) {
                break;
            }
        }
    }
    throw lastError || new Error("所有域名均签到失败");
}

// 执行签到流程
async function performSign(domain) {
    const baseUrl = `https://${domain}`;
    const result = {
        success: false,
        message: "",
        points: "未知",
        continuousDays: 0,
        totalDays: 0,
        isRepeat: false
    };

    // 1. 访问首页验证 Cookie
    $.log("🔍 验证 Cookie 有效性...");
    const homeHtml = await request({
        url: `${baseUrl}/forum.php?mobile=no`,
        headers: buildHeaders(config.cookie),
        timeout: 20000
    });

    // 优先通过提取用户名判断是否登录（比关键词匹配更准确）
    const nameMatch = homeHtml.match(/title="访问我的空间">(.*?)<\/a>/);
    if (!nameMatch) {
        if (homeHtml.includes("登录") && (homeHtml.includes("password") || homeHtml.includes("member.php?mod=logging"))) {
            throw new Error("Cookie 已失效，请重新获取");
        }
        throw new Error("Cookie 验证失败，未找到用户信息");
    }

    const userName = nameMatch[1].trim();
    $.log(`👤 当前登录用户: ${userName}`);
    if (config.username !== userName) {
        $prefs.setValueForKey(userName, "fuba_username");
        config.username = userName;
    }

    // 2. 检查今日是否已签到（直接复用 homeHtml，省去一次请求）
    if (homeHtml.includes("今日已签到") || homeHtml.includes("已经签到")) {
        $.log("📅 今日已签到过，跳过签到动作");
        result.success = true;
        result.isRepeat = true;
        result.message = "今日已签到";
        parsePointsInfo(homeHtml, result);
        return result;
    }

    // 3. 提取签到链接
    const signUrl = extractSignUrl(homeHtml);
    if (!signUrl) {
        throw new Error("无法提取签到链接，网站结构可能已更新");
    }

    // 4. 执行签到请求
    const fullSignUrl = signUrl.startsWith("http") ? signUrl : `${baseUrl}/${signUrl.replace(/^\//, "")}`;
    $.log(`🔗 签到链接: ${fullSignUrl}`);
    const signHtml = await request({
        url: fullSignUrl,
        headers: buildHeaders(config.cookie, `${baseUrl}/forum.php`),
        timeout: 15000
    });

    // 5. 刷新首页获取最新积分并二次校验签到状态
    const afterHtml = await request({
        url: `${baseUrl}/forum.php?mobile=no`,
        headers: buildHeaders(config.cookie),
        timeout: 20000
    });

    const isSuccess =
        signHtml.includes("今日已签到") ||
        signHtml.includes("签到成功") ||
        signHtml.includes("奖励") ||
        afterHtml.includes("今日已签到") ||
        afterHtml.includes("已经签到");

    if (!isSuccess) {
        throw new Error("签到请求已发送，但未检测到签到成功状态");
    }

    $.log("✅ 签到成功");
    result.success = true;
    result.message = "签到成功";
    parsePointsInfo(afterHtml, result);

    return result;
}

// 提取签到链接（修复 &amp; 转义，排除补签，增加 FormHash 兜底）
function extractSignUrl(html) {
    // 模式1：精确匹配常规签到链接
    let match = html.match(/plugin\.php\?id=fx_checkin:checkin(&amp;|&)formhash=[0-9a-zA-Z]+/);
    if (match) return match[0].replace(/&amp;/g, "&");

    // 模式2：匹配 href 中带 fx_checkin 且排除 resign 补签
    match = html.match(/href\s*=\s*['"]([^'"]*?plugin\.php\?id=fx_checkin(?!:resign)[^'"]*?)['"]/);
    if (match) return match[1].replace(/&amp;/g, "&");

    // 模式3：提取 FormHash 动态拼装兜底
    let hashMatch = html.match(/formhash=([0-9a-zA-Z]{8})/) || html.match(/var FX_FORMHASH\s*=\s*["']([0-9a-zA-Z]{8})["']/);
    if (hashMatch) {
        $.log(`💡 触发兜底逻辑，提取 FormHash: ${hashMatch[1]}`);
        return `plugin.php?id=fx_checkin:checkin&formhash=${hashMatch[1]}`;
    }

    return null;
}

// 解析页面积分和签到统计
function parsePointsInfo(html, result) {
    let pointsMatch = html.match(/<a.*?id="extcreditmenu".*?>(.*?)<\/a>/);
    if (pointsMatch) {
        result.points = pointsMatch[1].trim();
    } else {
        pointsMatch = html.match(/(?:积分|金币|金钱)[^\d]*(\d+)/);
        if (pointsMatch) result.points = pointsMatch[1];
    }

    const continuousMatch = html.match(/(?:已)?连续签到[：:]?\s*(\d+)\s*天/);
    if (continuousMatch) result.continuousDays = parseInt(continuousMatch[1], 10);

    const totalMatch = html.match(/累计签到[：:]?\s*(\d+)\s*天/);
    if (totalMatch) result.totalDays = parseInt(totalMatch[1], 10);

    $.log(`📊 当前积分: ${result.points}, 连续: ${result.continuousDays}天, 累计: ${result.totalDays}天`);
}

// 更新本地统计数据（含本地天数推算兜底）
function updateLocalStats(result) {
    const today = new Date().toDateString();
    const lastDate = $prefs.valueForKey("fuba_last_sign_date");

    // 如果网页未返回天数，尝试用本地缓存推算
    if (result.continuousDays === 0) {
        const savedContinuous = parseInt($prefs.valueForKey("fuba_continuous_days"), 10) || 0;
        if (lastDate === today) {
            result.continuousDays = savedContinuous;
        } else {
            const yesterday = new Date();
            yesterday.setDate(yesterday.getDate() - 1);
            result.continuousDays = (lastDate === yesterday.toDateString()) ? savedContinuous + 1 : 1;
        }
    }

    if (result.totalDays === 0) {
        const savedTotal = parseInt($prefs.valueForKey("fuba_total_days"), 10) || 0;
        result.totalDays = (lastDate === today) ? savedTotal : savedTotal + 1;
    }

    $prefs.setValueForKey(today, "fuba_last_sign_date");
    $prefs.setValueForKey(String(result.continuousDays), "fuba_continuous_days");
    $prefs.setValueForKey(String(result.totalDays), "fuba_total_days");
    if (result.points !== "未知") $prefs.setValueForKey(result.points, "fuba_points");
}

// 发送通知
function sendNotification(result) {
    const subtitle = result.isRepeat ? "📅 今日已签到" : "✅ 签到成功";
    let message = `用户: ${config.username || "未知"}\n积分: ${result.points}`;
    if (result.continuousDays > 0) message += `\n连续签到: ${result.continuousDays} 天`;
    if (result.totalDays > 0) message += `\n累计签到: ${result.totalDays} 天`;
    $.notify("福利吧签到", subtitle, message);
}

// 构建请求头
function buildHeaders(cookie, referer = null) {
    const headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Cookie": cookie
    };
    if (referer) headers["Referer"] = referer;
    return headers;
}

// 网络请求封装（修复 QX 错误对象解析）
function request(options) {
    return new Promise((resolve, reject) => {
        const timeout = setTimeout(() => reject(new Error("请求超时")), options.timeout || 20000);
        $task.fetch(options).then(resp => {
            clearTimeout(timeout);
            if (resp.statusCode === 200) resolve(resp.body || "");
            else reject(new Error(`HTTP ${resp.statusCode}`));
        }, reason => {
            clearTimeout(timeout);
            reject(new Error(reason.error || String(reason)));
        });
    });
}

// 精简 Env 类
function Env(name) {
    this.name = name;
    this.log = console.log;
    this.notify = (title, subtitle, message) => {
        if (typeof $notify !== "undefined") $notify(title, subtitle, message);
        else console.log(`${title} - ${subtitle}: ${message}`);
    };
    this.done = () => { if (typeof $done !== "undefined") $done(); };
}
