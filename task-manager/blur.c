#include <gdk/gdkwayland.h>
#include <gtk/gtk.h>
#include <string.h>
#include <wayland-client.h>
#include "background-effect.h"

typedef struct {
    GtkWidget *widget;
    struct ext_background_effect_manager_v1 *manager;
    struct ext_background_effect_surface_v1 *effect;
    struct wl_compositor *compositor;
    struct wl_surface *surface;
    struct wl_registry *registry;
} Backdrop;

static void capabilities(void *data, struct ext_background_effect_manager_v1 *manager, uint32_t flags)
{
    Backdrop *b = data;
    GtkStyleContext *style = gtk_widget_get_style_context(b->widget);
    if ((flags & EXT_BACKGROUND_EFFECT_MANAGER_V1_CAPABILITY_BLUR) && b->compositor) {
        if (!b->effect)
            b->effect = ext_background_effect_manager_v1_get_background_effect(manager, b->surface);
        struct wl_region *region = wl_compositor_create_region(b->compositor);
        wl_region_add(region, 0, 0, G_MAXINT, G_MAXINT);
        ext_background_effect_surface_v1_set_blur_region(b->effect, region);
        wl_region_destroy(region);
        gtk_style_context_add_class(style, "blurred");
    } else {
        if (b->effect)
            ext_background_effect_surface_v1_set_blur_region(b->effect, NULL);
        gtk_style_context_remove_class(style, "blurred");
    }
    gtk_widget_queue_draw(b->widget);
}

static const struct ext_background_effect_manager_v1_listener events = { capabilities };

static void global(void *data, struct wl_registry *registry, uint32_t name,
                   const char *interface, uint32_t version)
{
    Backdrop *b = data;
    (void)version;
    if (!strcmp(interface, ext_background_effect_manager_v1_interface.name) && !b->manager) {
        b->manager = wl_registry_bind(registry, name, &ext_background_effect_manager_v1_interface, 1);
        ext_background_effect_manager_v1_add_listener(b->manager, &events, b);
    }
}

static void removed(void *data, struct wl_registry *registry, uint32_t name)
{
    (void)data; (void)registry; (void)name;
}
static const struct wl_registry_listener globals = { global, removed };

static void release(gpointer data)
{
    Backdrop *b = data;
    if (b->effect) ext_background_effect_surface_v1_destroy(b->effect);
    if (b->manager) ext_background_effect_manager_v1_destroy(b->manager);
    wl_registry_destroy(b->registry);
    g_free(b);
}

void enable_backdrop(GtkWidget *widget)
{
    GdkDisplay *display = gtk_widget_get_display(widget);
    if (!GDK_IS_WAYLAND_DISPLAY(display)) return;
    struct wl_surface *surface = gdk_wayland_window_get_wl_surface(gtk_widget_get_window(widget));
    if (!surface) return;
    Backdrop *old = g_object_get_data(G_OBJECT(widget), "task-manager-backdrop");
    if (old && old->surface == surface) return;
    Backdrop *b = g_new0(Backdrop, 1);
    b->widget = widget;
    b->surface = surface;
    b->compositor = gdk_wayland_display_get_wl_compositor(display);
    b->registry = wl_display_get_registry(gdk_wayland_display_get_wl_display(display));
    wl_registry_add_listener(b->registry, &globals, b);
    g_object_set_data_full(G_OBJECT(widget), "task-manager-backdrop", b, release);
}

void disable_backdrop(GtkWidget *widget)
{
    gtk_style_context_remove_class(gtk_widget_get_style_context(widget), "blurred");
    g_object_set_data(G_OBJECT(widget), "task-manager-backdrop", NULL);
}
