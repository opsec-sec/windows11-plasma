#!/usr/bin/python3
"""Windows-style task manager for Plasma. Metrics come from the Linux kernel."""
import os
import shlex
import shutil
import subprocess
import time
from collections import deque
from pathlib import Path

import gi
import psutil

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango


def label(text, style=None):
    widget = Gtk.Label(label=text, xalign=0)
    if style:
        widget.get_style_context().add_class(style)
    return widget


def button(text, callback, icon=None):
    widget = Gtk.Button(label=text)
    if icon:
        widget.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON))
        widget.set_always_show_image(True)
    widget.connect("clicked", callback)
    return widget


def amount(value):
    return f"{value / 1048576:,.1f} MB"


class Graph(Gtk.DrawingArea):
    def __init__(self, values, rgb, percent=False):
        super().__init__()
        self.values, self.rgb, self.percent = values, rgb, percent
        self.connect("draw", self.draw_history)

    def draw_history(self, widget, ctx):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        ctx.set_source_rgb(.16, .16, .16)
        ctx.paint()
        ctx.set_line_width(1)
        ctx.set_source_rgb(.24, .24, .24)
        for i in range(11):
            ctx.move_to(w*i/10, 0)
            ctx.line_to(w*i/10, h)
            ctx.move_to(0, h*i/10)
            ctx.line_to(w, h*i/10)
        ctx.stroke()
        scale = 100 if self.percent else max(1, max(self.values, default=1))
        points = [(w*(60-len(self.values)+i)/59, h*(1-min(1, v/scale))) for i,v in enumerate(self.values)]
        if not points:
            return
        ctx.move_to(points[0][0], h)
        for x, y in points:
            ctx.line_to(x, y)
        ctx.line_to(w, h)
        ctx.set_source_rgba(*self.rgb, .48)
        ctx.fill()
        ctx.move_to(*points[0])
        for point in points[1:]:
            ctx.line_to(*point)
        ctx.set_source_rgb(*self.rgb)
        ctx.stroke()


class Manager(Gtk.ApplicationWindow):
    pages = [("Processes", "view-grid-symbolic"), ("Performance", "speedometer-symbolic"),
             ("App history", "document-open-recent-symbolic"),
             ("Startup apps", "system-run-symbolic"), ("Users", "system-users-symbolic"),
             ("Details", "view-list-symbolic"), ("Services", "preferences-system-symbolic")]
    resources = {"CPU": (.20,.76,.85), "Memory": (.50,.61,.96), "Disk": (.55,.80,.42), "Network": (.89,.48,.71)}

    def __init__(self, app):
        super().__init__(application=app, title="Task Manager")
        self.set_default_size(980, 660)
        self.set_icon_name("utilities-system-monitor")
        self.resources = dict(type(self).resources)
        self.gpu_job = None
        self.gpu_name = ""
        if shutil.which("nvidia-smi") and Path("/proc/driver/nvidia/gpus").is_dir():
            self.resources["GPU"] = (.68,.48,.88)
        self.stats = {key: deque(maxlen=60) for key in self.resources}
        self.rates, self.processes, self.io_prev = {}, {}, {}
        self.history = {}
        self.resource = "CPU"
        self.last = time.monotonic()
        self.net = self.network_total()
        self.disks = self.disk_total()
        self.sorting = ("Name", False)
        self.expanded = False
        self.apps = {}
        for entry in Gio.AppInfo.get_all():
            exe = entry.get_executable()
            name = Path(exe).name.lower() if exe else ""
            if name and entry.should_show() and name not in {"env","sh","bash","flatpak","steam","wine","java","python","python3"}:
                self.apps.setdefault(name, entry)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(outer)
        header = Gtk.HeaderBar(show_close_button=True)
        header.pack_start(button("", self.toggle_nav, "open-menu-symbolic"))
        header.pack_start(Gtk.Image.new_from_icon_name("utilities-system-monitor", Gtk.IconSize.MENU))
        header.pack_start(label("Task Manager", "title"))
        self.set_titlebar(header)
        body = Gtk.Box()
        outer.pack_start(body, True, True, 0)
        self.nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=5)
        body.pack_start(self.nav, False, False, 0)
        self.nav_buttons = {}
        for name, icon in self.pages:
            b = button("", lambda _, n=name: self.go(n), icon)
            b.set_tooltip_text(name)
            b.get_accessible().set_name(name)
            self.nav.pack_start(b, False, False, 0)
            self.nav_buttons[name] = b
        options = button("", self.settings, "emblem-system-symbolic")
        options.set_tooltip_text("Update speed")
        self.nav.pack_end(options,False,False,0)
        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        pane.get_style_context().add_class("pane")
        body.pack_start(pane, True, True, 0)
        bar = Gtk.Box(spacing=5, margin=10)
        pane.pack_start(bar, False, False, 0)
        self.heading = label("", "heading")
        bar.pack_start(self.heading, True, True, 6)
        self.launch = button("Run new task", self.run_task, "list-add-symbolic")
        self.end = button("End task", self.end_task, "process-stop-symbolic")
        self.eff = button("Efficiency mode", self.efficiency, "power-profile-power-saver-symbolic")
        for b in (self.launch,self.end,self.eff):
            bar.pack_start(b, False, False, 0)
        self.stack = Gtk.Stack()
        pane.pack_start(self.stack, True, True, 0)
        self.scroller = Gtk.ScrolledWindow()
        self.stack.add_named(self.scroller, "list")
        self.tree = Gtk.TreeView(enable_search=True)
        self.scroller.add(self.tree)
        self.tree.get_selection().connect("changed", self.update_actions)
        self.perf = Gtk.Box(spacing=16, margin=14)
        self.stack.add_named(self.perf, "graphs")
        self.minis = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.perf.pack_start(self.minis, False, False, 0)
        self.graphs = []
        self.values = {}
        for name,rgb in self.resources.items():
            row = Gtk.Button()
            box = Gtk.Box(spacing=9, margin=3)
            mini = Graph(self.stats[name],rgb,name in ("CPU","Memory","GPU"))
            mini.set_size_request(65,45)
            self.graphs.append(mini)
            box.pack_start(mini,False,False,0)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            info.pack_start(label(name),False,False,0)
            self.values[name] = label("", "muted")
            info.pack_start(self.values[name],False,False,0)
            box.pack_start(info,True,True,0)
            row.add(box)
            row.connect("clicked",lambda _,n=name:self.select_resource(n))
            self.minis.pack_start(row,False,False,0)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=10)
        self.perf.pack_start(right,True,True,0)
        self.graph_title = label("CPU","large")
        self.graph_sub = label("","muted")
        right.pack_start(self.graph_title,False,False,0)
        right.pack_start(self.graph_sub,False,False,0)
        self.big = Graph(self.stats["CPU"], self.resources["CPU"], True)
        right.pack_start(self.big,True,True,0)
        right.pack_start(label("Last 60 samples","muted"),False,False,0)
        self.footer = label("")
        right.pack_start(self.footer,False,False,0)
        self.page = ""
        self.show_all()
        self.go("Processes")
        self.sample()
        self.period = 1
        self.timer = GLib.timeout_add_seconds(self.period, self.sample)
        self.connect("destroy",lambda *_: self.timer and GLib.source_remove(self.timer))
        self.connect("destroy",lambda *_: self.gpu_job and self.gpu_job.terminate())

    def settings(self, anchor):
        menu = Gtk.Menu()
        for seconds, text in ((1,"Normal (1 second)"), (3,"Low (3 seconds)"), (0,"Paused")):
            item = Gtk.MenuItem(label=("✓  " if seconds == self.period else "") + text)
            item.connect("activate",lambda _,s=seconds:self.set_period(s))
            menu.append(item)
        menu.show_all()
        menu.popup_at_widget(anchor,Gdk.Gravity.NORTH_EAST,Gdk.Gravity.SOUTH_WEST,None)

    def set_period(self, seconds):
        if self.timer: GLib.source_remove(self.timer)
        self.period = seconds
        self.timer = GLib.timeout_add_seconds(seconds,self.sample) if seconds else 0

    def toggle_nav(self, _):
        self.expanded = not self.expanded
        for name,b in self.nav_buttons.items():
            b.set_label(name if self.expanded else "")

    def go(self, page):
        if self.page == page:
            return
        self.page = page
        for name,b in self.nav_buttons.items():
            ctx = b.get_style_context()
            (ctx.add_class if name == page else ctx.remove_class)("active")
        self.heading.set_text(page)
        processes = page in ("Processes","Details")
        for b in (self.end,self.eff):
            b.set_visible(processes)
        self.stack.set_visible_child_name("graphs" if page == "Performance" else "list")
        if page == "Performance":
            self.select_resource(self.resource)
            return
        columns = {"Processes":["Name","Status","CPU","Memory","Disk"],
                   "Details":["Name","PID","User","Status","CPU","Memory"],
                   "Users":["User","Processes","Memory"],
                   "App history":["App (this session)","CPU time","Disk I/O"],
                   "Startup apps":["Name","Status","Source"],
                   "Services":["Service","Status","Description"]}[page]
        self.columns = columns
        self.tree.set_model(None)
        for col in self.tree.get_columns():
            self.tree.remove_column(col)
        self.model = Gtk.TreeStore(*([str]*len(columns)+[object]))
        for i,name in enumerate(columns):
            cell = Gtk.CellRendererText(ypad=6,xpad=8,ellipsize=Pango.EllipsizeMode.END)
            if page == "Processes" and name in ("CPU","Memory","Disk"):
                cell.set_property("cell-background","#193647")
                cell.set_property("xalign",1.0)
            col = Gtk.TreeViewColumn(name,cell,text=i)
            col.set_expand(i == 0 or (page == "Services" and i == 2))
            col.set_min_width(90 if i else 200)
            col.set_resizable(True)
            if processes:
                col.set_clickable(True)
                col.connect("clicked",lambda _,n=name:self.sort(n))
            self.tree.append_column(col)
        self.tree.set_model(self.model)
        self.tree.set_search_column(0)
        self.refresh_list()

    def sort(self,name):
        old, reverse = self.sorting
        self.sorting = name, not reverse if old == name else name in ("CPU","Memory","Disk")
        self.refresh_list()

    @staticmethod
    def network_total():
        return sum(n.bytes_recv+n.bytes_sent for k,n in psutil.net_io_counters(pernic=True).items() if k != "lo")

    @staticmethod
    def disk_total():
        return sum(n.read_bytes+n.write_bytes for k,n in psutil.disk_io_counters(perdisk=True).items()
                   if Path("/sys/block",k).exists() and not k.startswith(("loop","ram","zram")))

    def sample(self):
        now = time.monotonic()
        dt = max(.01,now-self.last)
        net,disks = self.network_total(),self.disk_total()
        self.rates = {"CPU":psutil.cpu_percent(), "Memory":psutil.virtual_memory().percent,
                      "Network":max(0,net-self.net)/dt,"Disk":max(0,disks-self.disks)/dt}
        if "GPU" in self.resources:
            if self.gpu_job and self.gpu_job.poll() is not None:
                line = self.gpu_job.communicate()[0].strip()
                self.gpu_job = None
                if line:
                    name, _, usage = line.rpartition(",")
                    if usage.strip().isdigit():
                        self.gpu_name = name
                        self.rates["GPU"] = float(usage)
            if self.gpu_job is None:
                try:
                    self.gpu_job = subprocess.Popen(
                        ["nvidia-smi","-i","0","--query-gpu=name,utilization.gpu","--format=csv,noheader,nounits"],
                        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
                except OSError:
                    self.values["GPU"].set_text("Unavailable")
        self.net,self.disks,self.last = net,disks,now
        entries,io = {},{}
        attrs = ["name","pid","create_time","username","memory_info","cpu_percent","io_counters","status","nice"]
        for proc in psutil.process_iter(attrs,ad_value=None):
            a = proc.info
            if a["create_time"] is None:
                continue
            ident = proc.pid,a["create_time"]
            counters = a["io_counters"]
            rate = None
            if counters:
                io[ident] = counters.read_bytes+counters.write_bytes
                if ident in self.io_prev:
                    rate = max(0,io[ident]-self.io_prev[ident])/dt
            name = a["name"] or str(proc.pid)
            app = self.apps.get(name.lower())
            cpu = a["cpu_percent"] or 0
            if app:
                totals = self.history.setdefault(app.get_display_name(),[0.0,0])
                totals[0] += cpu*dt/100
                totals[1] += (rate or 0)*dt
            entries[ident] = {"Name":name,"App":app.get_display_name() if app else None,
                              "PID":proc.pid,"User":a["username"] or "—","Status":a["status"] or "—",
                              "CPU":cpu/(psutil.cpu_count() or 1),
                              "Memory":a["memory_info"].rss if a["memory_info"] else 0,"Disk":rate}
        self.processes,self.io_prev = entries,io
        for key,v in self.rates.items():
            self.stats[key].append(v)
            self.values[key].set_text(f"{v:.0f}%" if key in ("CPU","Memory","GPU") else amount(v)+"/s")
        if self.page == "Performance":
            self.select_resource(self.resource)
        elif self.page in ("Processes","Details","Users","App history"):
            self.refresh_list()
        return True

    def select_resource(self,name):
        self.resource = name
        self.graph_title.set_text(name)
        self.graph_sub.set_text({"CPU":"Utilization (%)","Memory":"Physical memory in use (%)","GPU":self.gpu_name or "GPU utilization (%)",
                                 "Disk":"Read + write throughput (MB/s)","Network":"Send + receive throughput (MB/s)"}[name])
        self.big.values,self.big.rgb,self.big.percent = self.stats[name],self.resources[name],name in ("CPU","Memory","GPU")
        self.footer.set_text(f"{self.values[name].get_text()}     •     {len(self.processes)} processes     •     {psutil.cpu_count()} logical processors")
        for graph in [self.big,*self.graphs]:
            graph.queue_draw()

    def selected(self):
        model,it = self.tree.get_selection().get_selected()
        return model.get_value(it,len(self.columns)) if it and model else None

    def update_actions(self,*_):
        ident = self.selected()
        enabled = isinstance(ident,tuple) and ident in self.processes and ident[0] not in (1,os.getpid())
        self.end.set_sensitive(enabled)
        self.eff.set_sensitive(enabled)

    def refresh_list(self):
        selected = self.selected()
        adj = self.scroller.get_vadjustment()
        scroll = adj.get_value()
        collapsed = set()
        if self.page == "Processes":
            for row in self.model:
                if self.model.iter_has_child(row.iter) and not self.tree.row_expanded(row.path):
                    collapsed.add(row[0].split(" (")[0])
        self.tree.set_model(None)
        self.model.clear()
        restore = None
        expand = []
        if self.page in ("Details","Processes"):
            by,rev = self.sorting
            if by not in self.columns: by = "Name"
            def order(item):
                value = item[1][by]
                return value.casefold() if isinstance(value,str) else value if value is not None else -1
            ordered = sorted(self.processes.items(),key=order,reverse=rev)
            groups = [("Apps",[(k,v) for k,v in ordered if v["App"]]),
                      ("Background processes",[(k,v) for k,v in ordered if not v["App"]])] if self.page == "Processes" else [("",ordered)]
            for title,items in groups:
                parent = self.model.append(None,[f"{title} ({len(items)})"]+[""]*(len(self.columns)-1)+[None]) if title else None
                for ident,data in items:
                    fields = dict(data)
                    if title and data["App"]: fields["Name"] = data["App"]
                    fields.update(CPU=f'{data["CPU"]:.1f}%',Memory=amount(data["Memory"]),
                                  Disk="—" if data["Disk"] is None else amount(data["Disk"])+"/s")
                    it = self.model.append(parent,[str(fields[c]) for c in self.columns]+[ident])
                    if ident == selected: restore = it
                if parent and title not in collapsed:
                    expand.append(self.model.get_path(parent))
            if self.page == "Processes":
                for c in ("CPU","Memory","Disk"):
                    v = self.rates.get(c,0)
                    self.tree.get_column(self.columns.index(c)).set_title((amount(v)+"/s" if c=="Disk" else f"{v:.0f}%")+"\n"+c)
        elif self.page == "App history":
            for name,(seconds,io) in sorted(self.history.items()):
                self.model.append(None,[name,f"{seconds:.1f} s",amount(io),None])
        elif self.page == "Users":
            users = {}
            for v in self.processes.values():
                total = users.setdefault(v["User"],[0,0])
                total[0] += 1
                total[1] += v["Memory"]
            for user,(n,rss) in sorted(users.items()): self.model.append(None,[user,str(n),amount(rss),None])
        elif self.page == "Startup apps":
            files = {}
            dirs = [os.environ.get("XDG_CONFIG_HOME",str(Path.home()/".config")),*os.environ.get("XDG_CONFIG_DIRS","/etc/xdg").split(":")]
            for base in dirs:
                for path in sorted((Path(base)/"autostart").glob("*.desktop")): files.setdefault(path.name,path)
            for path in files.values():
                key = GLib.KeyFile()
                try:
                    key.load_from_file(str(path),GLib.KeyFileFlags.NONE)
                    group = "Desktop Entry"
                    try:
                        hidden = key.get_boolean(group,"Hidden")
                    except GLib.Error:
                        hidden = False
                    self.model.append(None,[key.get_locale_string(group,"Name",None),"Disabled" if hidden else "Configured",str(path.parent),None])
                except GLib.Error: continue
        elif self.page == "Services":
            try:
                result = subprocess.run(["systemctl","list-units","--type=service","--all","--no-legend","--plain","--no-pager"],
                                        capture_output=True,text=True,timeout=3,check=True)
                for line in result.stdout.splitlines():
                    parts = line.split(None,4)
                    if len(parts)==5: self.model.append(None,[parts[0],parts[3],parts[4],None])
            except (OSError,subprocess.SubprocessError):
                self.model.append(None,["Service list unavailable","","",None])
        self.tree.set_model(self.model)
        for path in expand: self.tree.expand_row(path,False)
        if restore: self.tree.get_selection().select_iter(restore)
        adj.set_value(scroll)
        self.update_actions()

    def dialog(self,text,kind,buttons):
        d = Gtk.MessageDialog(transient_for=self,modal=True,message_type=kind,buttons=buttons,text=text)
        response = d.run()
        d.destroy()
        return response

    def process_action(self,efficiency):
        ident = self.selected()
        if not ident: return
        try:
            proc = psutil.Process(ident[0])
            if proc.create_time()!=ident[1]: return
            question = ("Lower the scheduling priority of" if efficiency else "End")+f" {proc.name()} (PID {proc.pid})?"
            if self.dialog(question,Gtk.MessageType.QUESTION,Gtk.ButtonsType.YES_NO)!=Gtk.ResponseType.YES: return
            if efficiency: proc.nice(max(proc.nice(),10))
            else: proc.terminate()
        except psutil.Error as error:
            self.dialog(str(error),Gtk.MessageType.INFO,Gtk.ButtonsType.CLOSE)

    def end_task(self,_): self.process_action(False)
    def efficiency(self,_): self.process_action(True)

    def run_task(self,_):
        dialog = Gtk.Dialog(title="Run new task",transient_for=self,modal=True)
        dialog.add_buttons("Cancel",Gtk.ResponseType.CANCEL,"Run",Gtk.ResponseType.OK)
        entry = Gtk.Entry(placeholder_text="Program and arguments",margin=12,activates_default=True)
        dialog.get_content_area().add(entry)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.show_all()
        response = dialog.run()
        command = entry.get_text().strip()
        dialog.destroy()
        if response == Gtk.ResponseType.OK and command:
            try:
                subprocess.Popen(shlex.split(command),start_new_session=True)
            except (OSError,ValueError) as error: self.dialog(str(error),Gtk.MessageType.ERROR,Gtk.ButtonsType.CLOSE)


def activate(app):
    if app.get_active_window():
        app.get_active_window().present()
        return
    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme",True)
    css = Gtk.CssProvider()
    css.load_from_data(b"""
        window, headerbar {background:#202329; color:#f3f3f3;}
        .pane, treeview.view {background:#252525; color:#f1f1f1;}
        treeview.view:selected {background:#345269;}
        header button {background:#292929; color:#eeeeee; border-radius:0;}
        button {background:transparent; box-shadow:none; border:1px solid transparent; border-radius:5px;}
        button:hover, button.active {background:#373a3e;}
        button.active {border-left-color:#63c9f3;}
        .heading, .title {font-weight:bold;} .heading {font-size:16px;}
        .large {font-size:26px;} .muted {color:#bdbdbd;}
    """)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    Manager(app)


if __name__ == "__main__":
    app = Gtk.Application(application_id="org.windows11.TaskManager")
    app.connect("activate",activate)
    raise SystemExit(app.run())
