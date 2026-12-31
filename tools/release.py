"""Build both GitHub release assets in a new directory without uploading anything."""
import argparse
import hashlib
from pathlib import Path
import tempfile
from package import VERSION, ROOT, build


def bundle(output, repository):
    if output.exists():
        raise FileExistsError("请选择新的发布目录，现有文件不会覆盖。")
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        folder=Path(tmp)/"artifacts"
        archives=[build(folder,windows,repository) for windows in (False,True)]
        hashes="".join(hashlib.sha256(p.read_bytes()).hexdigest()+"  "+p.name+"\n" for p in archives)
        (folder/f"novel-agent-{VERSION}-SHA256SUMS.txt").write_text(hashes,encoding="ascii",newline="\n")
        folder.rename(output)
    print(f"已在本机生成 3 个文件。请核对后发布到 {repository} 的 v{VERSION} 正式版。")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--repository",required=True,help="GitHub 公开仓库 owner/repo")
    parser.add_argument("--out",type=Path,default=ROOT/"dist"/("v"+VERSION))
    args=parser.parse_args()
    bundle(args.out,args.repository)
