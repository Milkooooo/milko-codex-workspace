"""逐字核对关键场景的证据及先后顺序。只读，不输出正文。"""
import argparse
import json
import sys
from pathlib import Path


def check(draft, scenes):
    if not draft.strip() or not isinstance(scenes, list) or not scenes:
        raise ValueError("正文和场景清单均不能为空")
    errors = []
    for i, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict) or set(scene) != {"场景", "核对"}:
            raise ValueError(f"第{i}场需要场景名和核对表")
        name, rows = scene["场景"], scene["核对"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"第{i}场缺少场景名")
        if not isinstance(rows, list) or len(rows) < 3:
            errors.append(f"{name} 缺少事前、经过或结果的独立证据")
            continue
        cursor = 0
        for j, row in enumerate(rows, 1):
            if (not isinstance(row, list) or len(row) != 2
                    or not all(isinstance(x, str) for x in row)
                    or not row[0].strip()):
                raise ValueError(f"{name} 第{j}项应填写核对内容和正文原句")
            item, quote = (x.strip() for x in row)
            if not quote:
                errors.append(f"{name} · {item} 缺少原句")
                continue
            start = draft.find(quote)
            if start < 0:
                errors.append(f"{name} · {item} 正文找不到原句")
            elif draft.find(quote, start + 1) >= 0:
                errors.append(f"{name} · {item} 原句有多处匹配，请多引上下文")
            elif start < cursor:
                errors.append(f"{name} · {item} 顺序颠倒或重复使用了同一段")
            else:
                cursor = start + len(quote)
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path, help="核对清单 JSON")
    parser.add_argument("draft", nargs="?", type=Path, help="正文 UTF-8，省略时读标准输入")
    args = parser.parse_args()
    try:
        scenes = json.loads(args.review.read_text(encoding="utf-8-sig"))
        draft = (args.draft.read_text(encoding="utf-8-sig") if args.draft
                 else sys.stdin.read())
        errors = check(draft, scenes)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if errors:
        print("退回复核", *errors, sep="\n", file=sys.stderr)
        return 1
    print(f"{len(scenes)} 场引文和顺序已核对。仍须通读语义、详略与转场。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
