#!/usr/bin/python3
"""Windows-style task manager for Plasma. Metrics come from the Linux kernel."""
import os
import ctypes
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
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

TEXT = {
    "Task Manager":"Диспетчер задач", "Processes":"Процессы","Performance":"Производительность",
    "App history":"Журнал приложений","Startup apps":"Автозагрузка приложений","Users":"Пользователи",
    "Details":"Сведения","Services":"Службы","Settings":"Параметры","Run new task":"Запустить новую задачу",
    "End task":"Завершить задачу","Efficiency mode":"Режим эффективности","Name":"Имя","Status":"Состояние",
    "CPU":"ЦП","Memory":"Память","Disk":"Диск","Network":"Сеть","User":"Имя пользователя","Service":"Имя",
    "Source":"Расположение","Description":"Описание","App (this session)":"Имя приложения","CPU time":"Время ЦП",
    "Disk I/O":"Дисковый ввод-вывод","Utilization":"Использование","Speed":"Скорость","Logical processors":"Логических процессоров",
    "Up time":"Время работы","Cores":"Ядра","In use":"Используется","Available":"Доступно","Installed":"Установлено",
    "Throughput":"Пропускная способность","GPU":"Графический процессор",
}


def tr(text):
    return TEXT.get(text,text)


def label(text, style=None):
    widget = Gtk.Label(label=tr(text), xalign=0)
    if style:
        widget.get_style_context().add_class(style)
    return widget


def glyph(icon, size=18):
    path = Path(__file__).with_name("icons") / (icon + ".svg")
    return Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path),size,size,True))


def button(text, callback, icon=None):
    widget = Gtk.Button(label=tr(text))
    if icon:
        widget.set_image(glyph(icon))
        widget.set_always_show_image(True)
    widget.connect("clicked", callback)
    return widget


def amount(value):
    return f"{value / 1048576:.1f}".replace(".",",")+" МБ"


class Graph(Gtk.DrawingArea):
    def __init__(self, values, rgb, percent=False):
        super().__init__()
        self.values, self.rgb, self.percent = values, rgb, percent
        self.connect("draw", self.draw_history)

    def draw_history(self, widget, ctx):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        ctx.set_source_rgb(.105, .105, .105)
        ctx.paint()
        ctx.set_line_width(1)
        ctx.set_source_rgb(.15, .15, .15)
        if w > 100:
            for i in range(21):
                ctx.move_to(w*i/20, 0)
                ctx.line_to(w*i/20, h)
            for i in range(11):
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
    pages = [("Processes", "apps"), ("Performance", "pulse"),
             ("App history", "history"), ("Startup apps", "top_speed"),
             ("Users", "people"), ("Details", "text_bullet_list"), ("Services", "puzzle_piece")]
    resources = {"CPU": (.20,.76,.85), "Memory": (.50,.61,.96), "Disk": (.55,.80,.42), "Network": (.89,.48,.71)}

    def __init__(self, app):
        super().__init__(application=app, title=tr("Task Manager"))
        visual = self.get_screen().get_rgba_visual()
        library = Path(__file__).with_name("backdrop.so")
        if visual and library.is_file():
            self.set_visual(visual)
            native = ctypes.CDLL(str(library))
            native.enable_backdrop.argtypes = [ctypes.c_void_p]
            native.enable_backdrop.restype = None
            native.disable_backdrop.argtypes = [ctypes.c_void_p]
            native.disable_backdrop.restype = None
            pointer = ctypes.pythonapi.PyCapsule_GetPointer
            pointer.argtypes = [ctypes.py_object,ctypes.c_char_p]
            pointer.restype = ctypes.c_void_p
            def update_backdrop(widget, *_):
                effect = native.enable_backdrop if widget.get_mapped() and widget.is_active() else native.disable_backdrop
                effect(pointer(widget.__gpointer__,None))
            self.connect("map",update_backdrop)
            self.connect("notify::is-active",update_backdrop)
            self.connect("unmap",lambda widget: native.disable_backdrop(pointer(widget.__gpointer__,None)))
        self.set_default_size(755, 528)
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
        self.disks,self.disk_busy = self.disk_total()
        self.disk_percent = 0
        self.sorting = ("Memory", True)
        self.expanded = False
        self.apps = {}
        for entry in Gio.AppInfo.get_all():
            exe = entry.get_executable()
            name = Path(exe).name.lower() if exe else ""
            if name and entry.should_show() and name not in {"env","sh","bash","flatpak","steam","wine","java","python","python3"}:
                self.apps.setdefault(name, entry)
                self.apps.setdefault(entry.get_display_name().casefold(),entry)
                self.apps.setdefault((entry.get_id() or "").removesuffix(".desktop").split(".")[-1].casefold(),entry)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(outer)
        header = Gtk.HeaderBar(show_close_button=False,spacing=8)
        title_icon = Gtk.Image.new_from_icon_name("utilities-system-monitor", Gtk.IconSize.MENU)
        title_icon.set_pixel_size(16)
        header.pack_start(title_icon)
        header.pack_start(label("Task Manager", "title"))
        self.search = Gtk.SearchEntry(placeholder_text="Введите имя, пользователя или PID…")
        self.search.set_size_request(260,32)
        self.search.set_valign(Gtk.Align.CENTER)
        header.set_custom_title(self.search)
        self.search.connect("search-changed",lambda _: self.refresh_list() if self.page in ("Processes","Details") else None)
        controls = Gtk.Box()
        for icon, tip, action in (("subtract","Minimize",self.iconify),("square","Maximize",self.toggle_maximize),("dismiss","Close",self.close)):
            control = button("",lambda _, f=action:f(),icon)
            control.set_name("caption-"+icon)
            control.set_tooltip_text(tip)
            controls.pack_start(control,False,False,0)
        header.pack_end(controls)
        self.set_titlebar(header)
        body = Gtk.Box()
        body.set_name("task-manager-body")
        outer.pack_start(body, True, True, 0)
        self.nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=3)
        self.nav.set_size_request(40,-1)
        self.nav.set_name("navigation")
        self.nav_labels = {}
        self.nav.pack_start(self.nav_button("",self.toggle_nav,"navigation"),False,False,0)
        body.pack_start(self.nav, False, False, 0)
        self.nav_buttons = {}
        for name, icon in self.pages:
            b = self.nav_button(name, lambda _, n=name: self.go(n), icon)
            b.set_tooltip_text(tr(name))
            b.get_accessible().set_name(tr(name))
            self.nav.pack_start(b, False, False, 0)
            self.nav_buttons[name] = b
        options = self.nav_button("Settings", self.settings, "settings")
        self.options = options
        options.set_tooltip_text("Параметры")
        self.nav.pack_end(options,False,False,0)
        pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        pane.get_style_context().add_class("pane")
        body.pack_start(pane, True, True, 0)
        bar = Gtk.Box(spacing=4)
        bar.set_name("commandbar")
        bar.set_size_request(-1,49)
        pane.pack_start(bar, False, False, 0)
        self.heading = label("", "heading")
        bar.pack_start(self.heading, True, True, 16)
        self.launch = button("Run new task", self.run_task, "window_new")
        self.end = button("End task", self.end_task, "prohibited")
        self.eff = button("Efficiency mode", self.efficiency, "leaf_two")
        more = button("",self.settings,"more_horizontal")
        more.set_tooltip_text("Update speed")
        for b in (self.launch,self.end,self.eff,more):
            b.set_valign(Gtk.Align.CENTER)
            bar.pack_start(b, False, False, 0)
        self.stack = Gtk.Stack()
        pane.pack_start(self.stack, True, True, 0)
        self.scroller = Gtk.ScrolledWindow()
        self.stack.add_named(self.scroller, "list")
        self.tree = Gtk.TreeView(enable_search=True)
        self.tree.connect("button-press-event",self.row_menu)
        self.scroller.add(self.tree)
        self.tree.get_selection().connect("changed", self.update_actions)
        self.perf = Gtk.Box(spacing=16, margin=14)
        self.stack.add_named(self.perf, "graphs")
        self.minis = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.minis.set_size_request(192,-1)
        self.perf.pack_start(self.minis, False, False, 0)
        self.graphs = []
        self.values = {}
        self.tiles = {}
        for name,rgb in self.resources.items():
            row = Gtk.Button()
            self.tiles[name] = row
            box = Gtk.Box(spacing=9, margin=3)
            mini = Graph(self.stats[name],rgb,name in ("CPU","Memory","GPU"))
            mini.set_size_request(65,45)
            self.graphs.append(mini)
            box.pack_start(mini,False,False,0)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            info.pack_start(label("Графический процессор 0" if name == "GPU" else name),False,False,0)
            resource_title = info.get_children()[0]
            resource_title.set_ellipsize(Pango.EllipsizeMode.END)
            resource_title.set_max_width_chars(14)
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
        title_row = Gtk.Box(spacing=8)
        title_row.pack_start(self.graph_title,True,True,0)
        self.hardware = label("")
        self.hardware.set_ellipsize(Pango.EllipsizeMode.END)
        self.hardware.set_max_width_chars(28)
        title_row.pack_end(self.hardware,False,True,0)
        right.pack_start(title_row,False,False,0)
        self.cpu_name = next((s.partition(":")[2].strip() for s in Path("/proc/cpuinfo").read_text().splitlines() if s.startswith("model name")), "")
        right.pack_start(self.graph_sub,False,False,0)
        self.big = Graph(self.stats["CPU"], self.resources["CPU"], True)
        right.pack_start(self.big,True,True,0)
        self.duration = label("60 seconds","muted")
        right.pack_start(self.duration,False,False,0)
        self.footer = Gtk.Grid(column_spacing=16,row_spacing=3,margin_bottom=8)
        right.pack_start(self.footer,False,False,0)
        self.page = ""
        self.connect("size-allocate",self.adapt_commands)
        self.show_all()
        for caption in self.nav_labels.values(): caption.hide()
        self.go("Processes")
        self.sample()
        self.period = 1
        self.timer = GLib.timeout_add_seconds(self.period, self.sample)
        self.connect("destroy",lambda *_: self.timer and GLib.source_remove(self.timer))
        self.connect("destroy",lambda *_: self.gpu_job and self.gpu_job.terminate())

    def settings(self, anchor):
        menu = Gtk.Menu()
        if anchor != self.options and self.page in ("Processes","Details"):
            for text,action in (("Завершить задачу",self.end_task),("Режим эффективности",self.efficiency)):
                item = Gtk.MenuItem(label=text)
                item.set_sensitive(self.end.get_sensitive())
                item.connect("activate",action)
                menu.append(item)
            menu.append(Gtk.SeparatorMenuItem())
        for seconds, text in ((1,"Обычная скорость обновления"), (3,"Низкая скорость обновления"), (0,"Приостановить обновление")):
            item = Gtk.MenuItem(label=("✓  " if seconds == self.period else "") + text)
            item.connect("activate",lambda _,s=seconds:self.set_period(s))
            menu.append(item)
        menu.show_all()
        menu.popup_at_widget(anchor,Gdk.Gravity.NORTH_EAST,Gdk.Gravity.SOUTH_WEST,None)

    def set_period(self, seconds):
        if self.timer: GLib.source_remove(self.timer)
        self.period = seconds
        self.timer = GLib.timeout_add_seconds(seconds,self.sample) if seconds else 0

    def nav_button(self,name,callback,icon):
        b = Gtk.Button()
        box = Gtk.Box(spacing=12)
        box.pack_start(glyph(icon),False,False,3)
        if name:
            self.nav_labels[name] = label(name)
            box.pack_start(self.nav_labels[name],False,False,0)
        b.add(box)
        b.connect("clicked",callback)
        return b

    def toggle_nav(self, _):
        self.expanded = not self.expanded
        for caption in self.nav_labels.values():
            caption.set_visible(self.expanded)
        self.nav.set_size_request(226 if self.expanded else 40,-1)
        self.adapt_commands()

    def adapt_commands(self,*_):
        available = self.get_allocated_width() - (230 if self.expanded else 46)
        processes = self.page in ("Processes","Details")
        self.end.set_visible(processes and available >= 650)
        self.eff.set_visible(processes and available >= 920)

    def row_menu(self,tree,event):
        if event.button != 3: return False
        hit = tree.get_path_at_pos(int(event.x),int(event.y))
        if not hit: return False
        tree.get_selection().select_path(hit[0])
        menu = Gtk.Menu()
        if self.page in ("Processes","Details"):
            for text,action in (("Завершить задачу",self.end_task),("Режим эффективности",self.efficiency)):
                item = Gtk.MenuItem(label=text)
                item.set_sensitive(self.end.get_sensitive())
                item.connect("activate",action)
                menu.append(item)
        model,it = tree.get_selection().get_selected()
        text = "\t".join(model.get_value(it,i) for i in range(len(self.columns)))
        copy = Gtk.MenuItem(label="Копировать")
        copy.connect("activate",lambda _: Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text,-1))
        menu.append(copy)
        menu.show_all()
        menu.popup_at_pointer(event)
        return True

    def toggle_maximize(self):
        if self.is_maximized(): self.unmaximize()
        else: self.maximize()

    def go(self, page):
        if self.page == page:
            return
        self.page = page
        for name,b in self.nav_buttons.items():
            ctx = b.get_style_context()
            (ctx.add_class if name == page else ctx.remove_class)("active")
        self.heading.set_text(tr(page))
        processes = page in ("Processes","Details")
        self.search.set_visible(page != "Performance")
        self.search.set_sensitive(processes)
        for b in (self.end,self.eff):
            b.set_visible(processes)
        self.adapt_commands()
        self.stack.set_visible_child_name("graphs" if page == "Performance" else "list")
        if page == "Performance":
            self.select_resource(self.resource)
            return
        columns = {"Processes":["Name","Status","CPU","Memory","Disk","Network"],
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
            cell = Gtk.CellRendererText(ypad=4,xpad=8,ellipsize=Pango.EllipsizeMode.END)
            metric = page == "Processes" and i >= 2
            if metric:
                cell.set_property("xalign",1.0)
            col = Gtk.TreeViewColumn(tr(name),cell,text=i)
            if page == "Processes" and i == 0:
                icon = Gtk.CellRendererPixbuf(xpad=4)
                col.pack_start(icon,False)
                col.reorder(icon,0)
                col.set_cell_data_func(icon,self.process_icon)
                col.set_cell_data_func(cell,self.process_name)
            if metric:
                col.set_alignment(1)
                col.set_cell_data_func(cell,self.heat_cell,name)
            if page == "Processes" and name == "Status":
                cell.set_property("foreground","#7abb73")
                cell.set_property("xalign",1.0)
                leaf = glyph("leaf_two",16).get_pixbuf()
                indicator = Gtk.CellRendererPixbuf(xpad=6)
                indicator.set_property("pixbuf",leaf)
                col.pack_end(indicator,False)
                col.set_cell_data_func(indicator,lambda _,renderer,model,it,_data:
                    renderer.set_property("visible", (self.processes.get(model.get_value(it,len(self.columns)),{}).get("Nice") or 0)>=10))
            col.set_expand(page != "Processes" and (i == 0 or (page == "Services" and i == 2)))
            if page == "Processes":
                col.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
                col.set_fixed_width((234,120,73,73,73,76)[i])
            else:
                col.set_min_width(85 if i else 150)
            col.set_resizable(True)
            if processes and name != "Network":
                col.set_clickable(True)
                col.connect("clicked",lambda _,n=name:self.sort(n))
            self.tree.append_column(col)
        self.tree.set_model(self.model)
        if page == "Processes":
            self.tree.append_column(Gtk.TreeViewColumn())
        self.tree.set_search_column(0)
        self.refresh_list()

    def process_icon(self,col,cell,model,it,_):
        data = self.processes.get(model.get_value(it,len(self.columns)))
        cell.set_property("visible",bool(data))
        if data:
            app = self.apps.get(data["Name"].lower())
            cell.set_property("gicon",(app and app.get_icon()) or Gio.ThemedIcon.new("application-x-executable"))

    def process_name(self,col,cell,model,it,_):
        group = model.get_value(it,len(self.columns)) is None
        cell.set_property("foreground","#a8d8ef" if group else "#f4f4f4")
        cell.set_property("size-points",11 if group else 10)
        cell.set_property("ypad",8 if group else 4)

    def heat_cell(self,col,cell,model,it,name):
        data = self.processes.get(model.get_value(it,len(self.columns)))
        if not data:
            cell.set_property("cell-background-set",False)
            return
        value = data.get(name) or 0
        if name == "Memory": value /= 10485760
        if name == "Disk": value /= 1048576
        level = min(1,value/15)
        cell.set_property("cell-background","#%02x%02x%02x"%(15,int(34+14*level),int(55+43*level)))

    def sort(self,name):
        old, reverse = self.sorting
        self.sorting = name, not reverse if old == name else name in ("CPU","Memory","Disk")
        self.refresh_list()

    @staticmethod
    def network_total():
        return sum(n.bytes_recv+n.bytes_sent for k,n in psutil.net_io_counters(pernic=True).items() if k != "lo")

    @staticmethod
    def disk_total():
        drives = {k:n for k,n in psutil.disk_io_counters(perdisk=True).items()
                  if Path("/sys/block",k).exists() and not k.startswith(("loop","ram","zram"))}
        return sum(n.read_bytes+n.write_bytes for n in drives.values()),{k:n.busy_time for k,n in drives.items()}

    def sample(self):
        now = time.monotonic()
        dt = max(.01,now-self.last)
        net = self.network_total()
        disks,busy = self.disk_total()
        self.disk_percent = min(100,max((max(0,t-self.disk_busy.get(k,t))/dt/10 for k,t in busy.items()),default=0))
        self.disk_busy = busy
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
        attrs = ["name","pid","ppid","create_time","username","memory_info","cpu_percent","io_counters","status","nice"]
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
                              "PID":proc.pid,"Parent":a["ppid"],"User":a["username"] or "—","Status":a["status"] or "—",
                              "CPU":cpu/(psutil.cpu_count() or 1),"Nice":a["nice"],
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
        self.graph_title.set_text(tr(name))
        self.graph_sub.set_text({"CPU":"% использования","Memory":"Использование физической памяти (%)","GPU":"% использования",
                                 "Disk":"Чтение и запись (МБ/с)","Network":"Отправка и получение (МБ/с)"}[name])
        self.big.values,self.big.rgb,self.big.percent = self.stats[name],self.resources[name],name in ("CPU","Memory","GPU")
        for key,tile in self.tiles.items():
            ctx = tile.get_style_context()
            (ctx.add_class if key == name else ctx.remove_class)("selected-resource")
        self.hardware.set_text(self.cpu_name if name == "CPU" else self.gpu_name if name == "GPU" else "")
        self.duration.set_text(f"{60 * (getattr(self,'period',1) or 1)} секунд")
        vm = psutil.virtual_memory()
        if name == "CPU":
            freq = psutil.cpu_freq()
            uptime = int(time.time()-psutil.boot_time())
            metrics = [("Utilization",self.values[name].get_text()),("Speed",f"{freq.current/1000:.2f} GHz" if freq else "—"),
                       ("Logical processors",str(psutil.cpu_count())),("Processes",str(len(self.processes))),
                       ("Up time",f"{uptime//86400}:{uptime//3600%24:02}:{uptime//60%60:02}:{uptime%60:02}"),("Cores",str(psutil.cpu_count(logical=False) or "—"))]
        elif name == "Memory":
            metrics = [("In use",amount(vm.total-vm.available)),("Available",amount(vm.available)),("Installed",amount(vm.total))]
        else:
            metrics = [("Utilization" if name == "GPU" else "Throughput",self.values[name].get_text())]
        for child in self.footer.get_children(): self.footer.remove(child)
        for i,(caption,value) in enumerate(metrics):
            caption_widget = label(caption,"muted")
            caption_widget.set_ellipsize(Pango.EllipsizeMode.END)
            self.footer.attach(caption_widget,i%3,(i//3)*2,1,1)
            self.footer.attach(label(value,"metric"),i%3,(i//3)*2+1,1,1)
        self.footer.show_all()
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
        opened = {row[len(self.columns)] for row in self.model if self.tree.row_expanded(row.path)}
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
            query = self.search.get_text().casefold().strip()
            if query:
                ordered = [(k,v) for k,v in ordered if any(query in str(v[c] or "").casefold() for c in ("Name","App","PID","User"))]
            parents = {}
            children = {}
            if self.page == "Processes":
                by_pid = {k[0]:(k,v) for k,v in ordered}
                for ident,data in ordered:
                    parent = by_pid.get(data["Parent"])
                    if parent and parent[0] != ident and parent[1]["Name"] == data["Name"]:
                        parents[ident] = parent[0]
                        children.setdefault(parent[0],[]).append((ident,data))
            def append(ident,data,parent=None):
                nonlocal restore
                fields = dict(data)
                if self.page == "Processes":
                    name = data["App"] or data["Name"]
                    n = len(children.get(ident,()))
                    fields["Name"] = f"{name} ({n+1})" if n else name
                    fields["Status"] = "Ⅱ" if data["Status"] == "stopped" else ""
                    fields["Network"] = "—"
                fields.update(CPU=f'{data["CPU"]:.1f}%'.replace(".",","),Memory=amount(data["Memory"]),
                              Disk="—" if data["Disk"] is None else amount(data["Disk"])+"/с")
                it = self.model.append(parent,[str(fields[c]) for c in self.columns]+[ident])
                if ident == selected: restore = it
                if ident in opened: expand.append(self.model.get_path(it))
                for child,values in children.get(ident,()): append(child,values,it)
            for ident,data in ordered:
                if ident not in parents: append(ident,data)
            if self.page == "Processes":
                for c in ("CPU","Memory","Disk","Network"):
                    v = self.rates.get(c,0)
                    total = f"{self.disk_percent:.0f}%" if c=="Disk" else f"{v*8/1e6:.1f} Мбит/с" if c=="Network" else f"{v:.0f}%"
                    self.tree.get_column(self.columns.index(c)).set_title(total+"\n"+tr(c))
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
        window {background:#202020; color:#f3f3f3; font-family:"Segoe UI","Noto Sans",sans-serif; font-size:13px;}
        headerbar {background:#202020; color:#f3f3f3; min-height:46px; padding:0 0 0 16px; border:0; box-shadow:none;}
        headerbar entry {background:#2c2c2c; color:#eee; border:1px solid #414349; border-bottom-color:#747578; border-radius:5px; padding:0 9px; min-height:30px;}
        .pane, treeview.view {background:#191919; color:#f1f1f1;}
        .pane {border-radius:8px 0 0 0; border:1px solid #252525;}
        #navigation button {min-height:36px; padding:0 6px;}
        #commandbar {border-bottom:1px solid #303030; padding-right:8px;}
        treeview.view:selected {background:#345269;}
        button {background:transparent; box-shadow:none; border:1px solid transparent; border-radius:5px;}
        button:hover, button.active,button.selected-resource {background:#373a3e;}
        button.active {background-image:linear-gradient(#65cafa,#65cafa);background-size:3px 16px;background-position:left center;background-repeat:no-repeat;}
        button:disabled {opacity:.45;}
        #caption-subtract,#caption-square,#caption-dismiss {border:0;border-radius:0; min-width:44px;min-height:36px;padding:0;}
        #caption-dismiss:hover {background:#c42b1c;}
        treeview header button {background:#191919; color:#eee; border:0;border-right:1px solid #303030;border-bottom:1px solid #303030; border-radius:0;padding:5px 8px;}
        window.blurred, window.blurred #navigation {background:transparent;}
        window.blurred headerbar, window.blurred #task-manager-body {background:rgba(20,20,21,.74);}
        window.blurred #navigation button:hover,
        window.blurred #navigation button.active {background-color:rgba(82,84,88,.43);}
        window.blurred .pane {background:#191919;}
        window.blurred treeview.view, window.blurred stack, window.blurred scrolledwindow {background:transparent;}
        window.blurred treeview.view:selected {background:#345269;}
        window.blurred treeview header button {background:rgba(24,24,26,.16);}
        .title {font-size:13px; font-weight:normal;} .heading {font-size:16px;font-weight:600;}
        .large {font-size:27px;} .metric {font-size:20px;} .muted {color:#bdbdbd;font-size:12px;}
    """)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    Manager(app)


if __name__ == "__main__":
    app = Gtk.Application(application_id="org.windows11.TaskManager")
    app.connect("activate",activate)
    raise SystemExit(app.run())
