import argparse
import json
import struct
from . import core, media


def main():
    parser = argparse.ArgumentParser(description='Halo CE NES local game setup')
    parser.add_argument('command', nargs='?', choices=['inspect', 'validate', 'stage', 'build'])
    parser.add_argument('--xbox')
    parser.add_argument('--pc')
    parser.add_argument('--out')
    parser.add_argument('--i-own-the-games', action='store_true')
    parser.add_argument('--tools',help='reviewed Invader/ogg2wav folder')
    parser.add_argument('--definitions',help='pinned Invader tag-definition folder')
    parser.add_argument('--cc65',help='reviewed ca65/ld65 folder')
    parser.add_argument('--terrain-source',help='reviewed native terrain source project')
    parser.add_argument('--variant',choices=['main','terrain','both'],default='both')
    parser.add_argument('--terrain-map',choices=['bloodgulch','sidewinder','timberland'],default='bloodgulch')
    args = parser.parse_args()
    if args.command is None:
        from .app import launch
        launch()
        return 0
    try:
        if args.command == 'inspect':
            print(json.dumps(core.build_status(), indent=2))
            return 0
        if not args.xbox or not args.pc:
            parser.error('--xbox and --pc are required')
        if args.command == 'build':
            if not args.out:parser.error('--out is required for build')
            report=core.build(args.xbox,args.pc,args.out,args.i_own_the_games,
                tools=args.tools,definitions=args.definitions,cc65=args.cc65,terrain_source=args.terrain_source,
                variant=args.variant,terrain_map=args.terrain_map)
        elif args.command == 'stage':
            if not args.out:
                parser.error('--out is required for stage')
            report = core.stage(args.xbox, args.pc, args.out, args.i_own_the_games)
        else:
            report, _, _ = core.inspect(args.xbox, args.pc, args.i_own_the_games)
        print(json.dumps(report, indent=2))
        return 0
    except (media.InstallError, OSError, ValueError, struct.error) as exc:
        print(media.redact(str(exc)))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
