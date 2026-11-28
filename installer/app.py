"""Shared blue desktop setup for locally generated main and terrain ROMs."""
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk

from . import core, media, theme

VARIANTS = {'Both ROMs': 'both', 'Main ROM': 'main', 'Terrain ROM': 'terrain'}
TERRAIN_MAPS = {'Blood Gulch': 'bloodgulch'}


def launch():
    root = tk.Tk()
    root.title('H CE NES — Game setup')
    root.geometry('1020x900')
    root.minsize(900, 700)
    theme.apply(root)
    theme.Banner(root).pack(fill='x')
    scroll = theme.ScrollBody(root)
    scroll.pack(fill='both', expand=True)
    body = scroll.content
    ttk.Label(body, text='Build your NES game', style='Heading.TLabel').pack(anchor='w')
    ttk.Label(body, text='Main and terrain editions, prepared from your own game files.',
              style='Muted.TLabel').pack(anchor='w', pady=(4, 14))

    fields, editable = {}, []
    tabs = ttk.Notebook(body)
    tabs.pack(fill='x')
    media_tab = ttk.Frame(tabs, padding=14)
    tools_tab = ttk.Frame(tabs, padding=14)
    tabs.add(media_tab, text='01  Game files & ROMs')
    tabs.add(tools_tab, text='02  Build tools')

    def path_field(parent, key, label, hint, default='', images=False):
        ttk.Label(parent, text=label, style='Step.TLabel').pack(anchor='w', pady=(7, 2))
        if hint:
            ttk.Label(parent, text=hint, style='Muted.TLabel', wraplength=420).pack(anchor='w', pady=(0, 4))
        row = ttk.Frame(parent)
        row.pack(fill='x', pady=(0, 4))
        value = tk.StringVar(value=default)
        fields[key] = value
        entry = ttk.Entry(row, textvariable=value, style='Compact.TEntry', width=12)
        entry.pack(side='left', fill='x', expand=True)
        editable.append((entry, 'normal'))

        def pick_folder():
            selected = filedialog.askdirectory(parent=root, title=label)
            if selected:
                value.set(selected)

        button = ttk.Button(row, text='Choose folder', style='Compact.TButton', command=pick_folder)
        button.pack(side='left', padx=(8, 0))
        editable.append((button, 'normal'))
        if images:
            def pick_image():
                selected = filedialog.askopenfilename(parent=root, title=label,
                    filetypes=[('Disc images', '*.iso *.xiso'), ('All files', '*.*')])
                if selected:
                    value.set(selected)
            button = ttk.Button(row, text='Choose ISO', style='Compact.TButton', command=pick_image)
            button.pack(side='left', padx=(8, 0))
            editable.append((button, 'normal'))

    media_tab.columnconfigure(0, weight=3)
    media_tab.columnconfigure(1, weight=2)
    sources_panel = ttk.Frame(media_tab)
    sources_panel.grid(row=0, column=0, sticky='nsew', padx=(0, 14))
    path_field(sources_panel, 'xbox', 'Xbox Combat Evolved', 'Xbox disc image or extracted Maps folder.', images=True)
    path_field(sources_panel, 'pc', 'Retail PC Combat Evolved', 'PC disc image or installed game folder.', images=True)
    path_field(sources_panel, 'out', 'Save new builds to', 'An empty local folder for generated files and ROMs.')

    card = ttk.Frame(media_tab, style='Card.TFrame', padding=14)
    card.grid(row=0, column=1, sticky='nsew', pady=(4, 2))
    ttk.Label(card, text='YOUR ROMS', style='CardHeading.TLabel').pack(anchor='w')
    choices = ttk.Frame(card, style='Card.TFrame')
    choices.pack(fill='x', pady=(8, 0))
    variant = tk.StringVar(value='Both ROMs')
    terrain_map = tk.StringVar(value='Blood Gulch')
    ttk.Label(choices, text='Create', style='Card.TLabel').pack(anchor='w')
    variant_box = ttk.Combobox(choices, textvariable=variant, values=tuple(VARIANTS),
                              state='readonly', width=13)
    variant_box.pack(fill='x', pady=(4, 10))
    editable.append((variant_box, 'readonly'))
    ttk.Label(choices, text='Native terrain', style='Card.TLabel').pack(anchor='w')
    terrain_box = ttk.Combobox(choices, textvariable=terrain_map, values=tuple(TERRAIN_MAPS),
                              state='readonly', width=14)
    terrain_box.pack(fill='x', pady=(4, 6))
    editable.append((terrain_box, 'readonly'))
    summary = tk.StringVar()
    ttk.Label(card, textvariable=summary, style='CardMuted.TLabel', wraplength=300).pack(anchor='w', pady=(10, 0))
    ttk.Label(card, text='19 maps in each ROM\nSolo & split screen · Optional Zapper',
              style='CardMuted.TLabel', wraplength=300).pack(anchor='w', pady=(12, 0))

    defaults = {name: '' for name in ('tools', 'definitions', 'cc65', 'terrain_source')}
    prepared = core.ROOT / 'tools-local/developer-tools'
    if prepared.is_dir():
        defaults.update(tools=str(prepared / 'converters'),
                        definitions=str(prepared / 'invader/src/tag/hek/definition'),
                        cc65=str(prepared / 'cc65/bin'))
    if (core.ROOT / 'setup-sources.json').is_file():
        defaults['terrain_source'] = 'Included terrain source'
    tools_tab.columnconfigure((0, 1), weight=1, uniform='tools')
    for index, (key, label, hint) in enumerate((
        ('tools', 'PC conversion tools', 'Reviewed Invader and ogg2wav tools.'),
        ('definitions', 'Tag definitions', 'The matching reviewed Invader definition folder.'),
        ('cc65', 'NES build tools', 'The reviewed ca65 and ld65 folder.'),
        ('terrain_source', 'Terrain source project', 'Required when creating the terrain edition.'))):
        tool_card = ttk.Frame(tools_tab, padding=(0, 0, 12, 12))
        tool_card.grid(row=index // 2, column=index % 2, sticky='nsew')
        path_field(tool_card, key, label, hint, defaults[key])
    ttk.Label(tools_tab, text='Tools are checked before use. No program from a game disc is run.',
              style='Muted.TLabel', wraplength=790).grid(row=2, column=0, columnspan=2, sticky='w', pady=(12, 0))

    footer = ttk.Frame(root, padding=(22, 8, 22, 12))
    footer.pack(fill='x')
    owned = tk.BooleanVar(value=False)
    attestation = ttk.Checkbutton(footer, text='I own these copies and may use the supplied backups.', variable=owned)
    attestation.pack(anchor='w', pady=(0, 2))
    editable.append((attestation, 'normal'))
    ttk.Label(footer, text='File compatibility is checked; ownership is your attestation.',
              style='Muted.TLabel').pack(anchor='w', pady=(0, 10))
    status = tk.StringVar(value='Choose your game files, then validate them to get started.')
    status_label = ttk.Label(footer, textvariable=status, wraplength=880)
    status_label.pack(anchor='w', pady=(0, 8))
    root.bind('<Configure>', lambda event: status_label.configure(wraplength=max(300, event.width - 60))
              if event.widget is root else None, add='+')
    progress = ttk.Progressbar(footer, mode='determinate', maximum=100, value=0)
    progress.pack(fill='x')
    buttons = ttk.Frame(footer)
    buttons.pack(fill='x', pady=(10, 8))
    events = queue.Queue(maxsize=256)
    state = {'ctx': None, 'busy': False}
    log = tk.Text(footer, height=2, bg=theme.FIELD, fg=theme.MUTED, wrap='word', relief='flat',
                  padx=10, pady=5, font=('Segoe UI', 10), insertbackground=theme.ACCENT)
    log.pack(fill='x')
    build_info = core.build_status()

    def append_log(message):
        log.configure(state='normal')
        log.insert('end', message + '\n')
        if int(log.index('end-1c').split('.')[0]) > 180:
            log.delete('1.0', '50.0')
        log.see('end')
        log.configure(state='disabled')

    append_log(' '.join(build_info['blockers']) if not build_info['ready']
               else 'Ready to build test ROMs from your game files. Bot routing and hardware acceptance remain under test.')

    def update_selection(*_):
        include_terrain = VARIANTS[variant.get()] != 'main'
        terrain_box.configure(state='readonly' if include_terrain and not state['busy'] else 'disabled')
        main_text = 'Main: Classic renderer with architectural Blood Gulch bases.'
        terrain_text = f'Terrain: native {terrain_map.get()}; Classic rendering for the other 18 maps.'
        summary.set((main_text + '\n' + terrain_text) if variant.get() == 'Both ROMs'
                    else (main_text if variant.get() == 'Main ROM' else terrain_text))

    variant.trace_add('write', update_selection)
    terrain_map.trace_add('write', update_selection)
    update_selection()

    def emit(kind, **data):
        if kind != 'bytes':
            try:
                events.put_nowait((kind, data.get('message', '')))
            except queue.Full:
                pass

    def set_busy(busy):
        state['busy'] = busy
        for widget, idle in editable:
            widget.configure(state='disabled' if busy else idle)
        for button in (validate, stage):
            button.configure(state='disabled' if busy else 'normal')
        build.configure(state='normal' if not busy and core.build_status()['ready'] else 'disabled')
        cancel.configure(state='normal' if busy else 'disabled')
        update_selection()

    def start(action='validate'):
        if state['busy']:
            return
        values = {key: value.get().strip() for key, value in fields.items()}
        if values['terrain_source'] == 'Included terrain source':
            values['terrain_source'] = None
        attest = owned.get()
        selected_variant, selected_map = VARIANTS[variant.get()], TERRAIN_MAPS[terrain_map.get()]
        if not attest or not values['xbox'] or not values['pc'] or (action != 'validate' and not values['out']):
            status.set('Choose Xbox and PC game files and confirm ownership; staging also needs an output folder.')
            status_label.configure(style='Error.TLabel')
            return
        status_label.configure(style='TLabel')
        status.set('Checking your selected game files…')
        ctx = media.Context(emit)
        state['ctx'] = ctx
        set_busy(True)
        progress.configure(mode='indeterminate')
        progress.start()

        def work():
            try:
                if action == 'build':
                    report = core.build(values['xbox'], values['pc'], values['out'], attest, ctx,
                        tools=values['tools'], definitions=values['definitions'], cc65=values['cc65'],
                        terrain_source=values['terrain_source'], variant=selected_variant, terrain_map=selected_map)
                    message = 'Created ' + ', '.join(report['products']) + ' test ROMs. Output hashes verified.'
                    if not report['navigation']['route_quality_pass']:
                        message += ' Bot-routing limitations are recorded in build-receipt.json.'
                elif action == 'stage':
                    core.stage(values['xbox'], values['pc'], values['out'], attest, ctx)
                    message = 'Sources staged and verified. No ROM has been built.'
                else:
                    core.inspect(values['xbox'], values['pc'], attest, ctx)
                    message = 'Game files validated. You can stage them in a new local folder.'
                result = 'success'
            except media.Cancelled:
                message, result = 'Cancelled. Unfinished output is retained for inspection.', 'cancelled'
            except Exception as exc:
                message, result = media.redact(str(exc)), 'error'
            events.put(('done', (result, message)))
        threading.Thread(target=work, daemon=True).start()

    validate = ttk.Button(buttons, text='Validate files', command=lambda: start('validate'))
    validate.pack(side='left')
    stage = ttk.Button(buttons, text='Stage sources', command=lambda: start('stage'))
    stage.pack(side='left', padx=8)
    build = ttk.Button(buttons, text='Build test ROMs', style='Primary.TButton',
                       state='normal' if build_info['ready'] else 'disabled', command=lambda: start('build'))
    build.pack(side='left')
    cancel = ttk.Button(buttons, text='Cancel', state='disabled',
                        command=lambda: state['ctx'].cancel() if state['ctx'] else None)
    cancel.pack(side='right')

    def poll():
        while True:
            try:
                kind, message = events.get_nowait()
            except queue.Empty:
                break
            if kind == 'done':
                result, message = message
                set_busy(False)
                progress.stop()
                progress.configure(mode='determinate', value=0)
                status_label.configure(style='Success.TLabel' if result == 'success'
                                       else 'Error.TLabel' if result == 'error' else 'TLabel')
            status.set(message)
            if message:
                append_log(message)
        root.after(100, poll)

    def close():
        if state['busy']:
            state['ctx'].cancel()
            status.set('Cancelling safely. Close the window after cancellation finishes.')
        else:
            root.destroy()

    root.protocol('WM_DELETE_WINDOW', close)
    poll()
    root.mainloop()
