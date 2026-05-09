# Clock in

## 依赖
安装 Python3 依赖：

```text
curl_cffi
```


## 公共环境变量

这些变量对本仓库所有签到脚本生效：

| 变量名 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `CLOCKIN_RANDOM_DELAY` | 否 | `true` | 是否随机延迟执行 |
| `CLOCKIN_RANDOM_DELAY_MAX` | 否 | `3600` | 最大随机延迟秒数 |
| `CLOCKIN_NOTIFY_ONLY_FAILURE` | 否 | `true` | 是否只推送失败消息；设为 `false` 时成功和失败都会推送 |

## 脚本环境变量
参考脚本内注释




