"""Local graph CLI and stdio service. Data and edits can be piped through stdin."""
import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing, nullcontext
from .agent import TOOLS, query, readonly, serve
from .core import Atlas, canonical
from .streams import ingest_stream


def options():
    p=argparse.ArgumentParser(prog="python -m memory")
    p.add_argument("--db",required=True,help="Private SQLite path outside any repository")
    sub=p.add_subparsers(dest="command",required=True)
    ingest=sub.add_parser("ingest",help="Ingest evidence from Android or a speech worker")
    ingest.add_argument("input",nargs="?",default="-",help="JSONL path or stdin")
    ingest.add_argument("--epoch-ms",type=int,help="Session time for rows without wall time")
    ingest.add_argument("--no-labels",action="store_true")
    ingest.add_argument("--sync-device",action="store_true",help="Allow newer Android revisions with unchanged originals")
    read=sub.add_parser("query")
    read.add_argument("operation",choices=list(TOOLS))
    read.add_argument("payload",nargs="?",default="{}",help="JSON object or - for stdin")
    patch=sub.add_parser("speaker-patch",help="Preview a portable speaker patch, optionally apply it")
    patch.add_argument("input",nargs="?",default="-")
    patch.add_argument("--apply",action="store_true",help="Record all decisions after checking their bases")
    sub.add_parser("mcp",help="Read-only MCP over stdio")
    prepare=sub.add_parser("prepare",help="Read the next bounded observation page without advancing")
    prepare.add_argument("--producer",required=True)
    sub.add_parser("compile",help="Submit a proposal page from stdin with a current ticket")
    sub.add_parser("put-passage",help="Bind a local text embedding to current source revisions from stdin")
    for op in ("review","propose"):
        cmd=sub.add_parser(op)
        cmd.add_argument("payload",nargs="?",default="-",help="JSON object or - for stdin")
    erase=sub.add_parser("forget",help="Erase a session and dependent graph entries")
    erase.add_argument("--session",required=True)
    erase.add_argument("--erase",action="store_true",required=True)
    return p


def fields(payload):
    if payload=="-":
        payload=sys.stdin.read(65537)
    if len(payload)>65536:
        raise ValueError()
    obj=json.loads(payload)
    if not isinstance(obj,dict):
        raise ValueError()
    return obj


def run(args):
    if args.command=="put-passage":
        from .passages import put
        payload=fields("-")
        with closing(Atlas(args.db)) as graph:
            return put(graph,**payload)
    if args.command=="prepare":
        from .compiler import request
        with closing(readonly(args.db)) as graph:
            return request(graph,args.producer)
    if args.command=="compile":
        from .compiler import submit
        payload=fields("-")
        with closing(Atlas(args.db)) as graph:
            return submit(graph,**payload)
    if args.command=="speaker-patch":
        from pathlib import Path
        from .patches import apply_speakers
        path=Path(args.db).resolve(strict=True)
        with (nullcontext(sys.stdin.buffer) if args.input=="-" else open(args.input,"rb")) as src:
            content=src.read(4_194_305)
        if len(content)>4_194_304:
            raise ValueError("Patch too large")
        with closing(Atlas(path) if args.apply else readonly(path)) as graph:
            return apply_speakers(graph,json.loads(content),apply=args.apply)
    if args.command in ("query","mcp"):
        with closing(readonly(args.db)) as graph:
            if args.command=="mcp":
                return serve(graph)
            return query(graph,args.operation,fields(args.payload))
    with closing(Atlas(args.db)) as graph:
        if args.command=="ingest":
            with (nullcontext(sys.stdin.buffer) if args.input=="-" else open(args.input,"rb")) as src:
                return ingest_stream(graph,src,epoch=args.epoch_ms,labels=not args.no_labels,
                                     sync_device=args.sync_device)
        if args.command=="forget":
            return {"erased":graph.forget(args.session)}
        data=fields(args.payload)
        if args.command=="propose":
            return {"id":graph.propose(**data)}
        return {"revision":graph.review(**data)}


def main():
    os.umask(0o077)
    args=options().parse_args()
    try:
        output=run(args)
        if output is not None:
            print(canonical(output))
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,RecursionError,
            OverflowError,sqlite3.Error,OSError) as error:
        # No transcript text, SQL or filenames in the default error path.
        hint="Check the database, input schema, timestamps and revision numbers."
        if isinstance(error,ValueError) and str(error).startswith("Invalid or conflicting input at line "):
            hint=str(error)
        print(hint,file=sys.stderr)
        return 2
    return 0


if __name__=="__main__":
    raise SystemExit(main())
