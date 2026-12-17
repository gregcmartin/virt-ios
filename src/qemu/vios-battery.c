/*
 * VIOS fixed, mains-powered battery for the Apple virtual iOS platform.
 * Build inside the pinned qemu-vphone tree with CONFIG_VRESEARCH101.
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#include "qemu/osdep.h"
#include "hw/virtio/virtio.h"
#include "hw/virtio/virtio-pci.h"
#include "hw/pci/pci.h"
#include "hw/pci/pci_ids.h"
#include "hw/qdev-properties.h"
#include "qemu/iov.h"
#include "qapi/error.h"

#define TYPE_VIOS_BATTERY "vios-battery"
#define TYPE_VIOS_BATTERY_PCI "vios-battery-pci"
#define VIOS_POWER_ID 0x1a07
OBJECT_DECLARE_SIMPLE_TYPE(ViosBattery, VIOS_BATTERY)
OBJECT_DECLARE_SIMPLE_TYPE(ViosBatteryPCI, VIOS_BATTERY_PCI)

struct ViosBattery {
    VirtIODevice parent_obj;
    VirtQueue *events;
    bool active;
    bool reported;
    bool external_power;
};

struct ViosBatteryPCI {
    VirtIOPCIProxy parent_obj;
    ViosBattery battery;
};

static void battery_config(VirtIODevice *dev, uint8_t *config)
{
    config[0] = 0; /* Battery installed */
}

static void battery_event(VirtIODevice *dev, VirtQueue *queue)
{
    ViosBattery *s = VIOS_BATTERY(dev);
    /*
     * One 12-byte power-source notification. Use bytes so that the
     * unaligned binary64 charge is identical on all host architectures.
     */
    const uint8_t full[] = {
        1,                                     /* state notification */
        0, 0, 0, 0, 0, 0, 0x59, 0x40,        /* 100.0 (little-endian) */
        s->external_power, 0, 1,              /* connected, charging, full */
    };
    VirtQueueElement *elem;
    if (!s->active || s->reported || !virtio_queue_ready(queue)) {
        return;
    }
    elem = virtqueue_pop(queue, sizeof(*elem));
    if (!elem) {
        return;
    }
    if (!elem->in_num || iov_size(elem->in_sg, elem->in_num) < sizeof(full)) {
        virtqueue_push(queue, elem, 0);
        g_free(elem);
        virtio_notify(dev, queue);
        return;
    }
    size_t written = iov_from_buf(elem->in_sg, elem->in_num, 0, full, sizeof(full));
    s->reported = (written == sizeof(full));
    virtqueue_push(queue, elem, written);
    g_free(elem);
    virtio_notify(dev, queue);
}

static void battery_init(Object *obj)
{
    VIOS_BATTERY(obj)->external_power = true;
}

static bool battery_power(Object *obj, Error **errp)
{
    return VIOS_BATTERY(obj)->external_power;
}

/* Reassert power after guest services start, even if the value is unchanged.
 * A pending report waits until the driver posts a writable descriptor. */
static void battery_set_power(Object *obj, bool connected, Error **errp)
{
    ViosBattery *s = VIOS_BATTERY(obj);
    s->external_power = connected;
    s->reported = false;
    if (s->active) {
        battery_event(VIRTIO_DEVICE(s), s->events);
    }
}

static int battery_status(VirtIODevice *dev, uint8_t status)
{
    ViosBattery *s = VIOS_BATTERY(dev);
    s->active = virtio_device_should_start(dev, status);
    if (s->active) {
        battery_event(dev, s->events);
    }
    return 0;
}

static void battery_reset(VirtIODevice *dev)
{
    ViosBattery *s = VIOS_BATTERY(dev);
    s->active = false;
    s->reported = false;
}

static uint64_t battery_features(VirtIODevice *dev, uint64_t bits, Error **errp)
{
    return bits;
}

static void battery_realize(DeviceState *device, Error **errp)
{
    VirtIODevice *dev = VIRTIO_DEVICE(device);
    virtio_init(dev, VIOS_POWER_ID, 1);
    dev->name = TYPE_VIOS_BATTERY;
    VIOS_BATTERY(device)->events = virtio_add_queue(dev, 64, battery_event);
}

static void battery_unrealize(DeviceState *device)
{
    VirtIODevice *dev = VIRTIO_DEVICE(device);
    virtio_del_queue(dev, 0);
    virtio_cleanup(dev);
}

static const VMStateDescription vmstate_battery = {
    .name = TYPE_VIOS_BATTERY,
    .version_id = 1,
    .minimum_version_id = 1,
    .fields = (const VMStateField[]) {
        VMSTATE_VIRTIO_DEVICE,
        VMSTATE_BOOL(reported, ViosBattery),
        VMSTATE_BOOL(external_power, ViosBattery),
        VMSTATE_END_OF_LIST()
    },
};

static void battery_class_init(ObjectClass *oc, const void *data)
{
    VirtioDeviceClass *vc = VIRTIO_DEVICE_CLASS(oc);
    object_class_property_add_bool(oc, "external-power", battery_power,
                                   battery_set_power);
    DEVICE_CLASS(oc)->vmsd = &vmstate_battery;
    vc->realize = battery_realize;
    vc->unrealize = battery_unrealize;
    vc->get_features = battery_features;
    vc->get_config = battery_config;
    vc->set_status = battery_status;
    vc->reset = battery_reset;
}

static const TypeInfo battery_type = {
    .name = TYPE_VIOS_BATTERY,
    .parent = TYPE_VIRTIO_DEVICE,
    .instance_size = sizeof(ViosBattery),
    .instance_init = battery_init,
    .class_init = battery_class_init,
};

static void battery_pci_init(Object *obj)
{
    ViosBatteryPCI *pci = VIOS_BATTERY_PCI(obj);
    virtio_instance_init_common(obj, &pci->battery, sizeof(pci->battery),
                                TYPE_VIOS_BATTERY);
}

static void battery_pci_realize(VirtIOPCIProxy *proxy, Error **errp)
{
    ViosBatteryPCI *s = VIOS_BATTERY_PCI(proxy);
    PCIDevice *pci = PCI_DEVICE(proxy);
    proxy->nvectors = 2; /* one configuration vector and one receive queue */
    if (!qdev_realize(DEVICE(&s->battery), BUS(&proxy->bus), errp)) {
        return;
    }
    pci_config_set_vendor_id(pci->config, PCI_VENDOR_ID_APPLE);
    pci_config_set_device_id(pci->config, VIOS_POWER_ID);
    pci->config[PCI_INTERRUPT_PIN] = 1;
}

static void battery_pci_class_init(ObjectClass *oc, const void *data)
{
    PCIDeviceClass *pc = PCI_DEVICE_CLASS(oc);
    set_bit(DEVICE_CATEGORY_MISC, DEVICE_CLASS(oc)->categories);
    VIRTIO_PCI_CLASS(oc)->realize = battery_pci_realize;
    pc->vendor_id = PCI_VENDOR_ID_APPLE;
    pc->device_id = VIOS_POWER_ID;
    pc->revision = VIRTIO_PCI_ABI_VERSION;
    pc->class_id = PCI_CLASS_SYSTEM_OTHER;
}

static const VirtioPCIDeviceTypeInfo battery_pci_type = {
    .generic_name = TYPE_VIOS_BATTERY_PCI,
    .instance_size = sizeof(ViosBatteryPCI),
    .instance_init = battery_pci_init,
    .class_init = battery_pci_class_init,
};

static void battery_register(void)
{
    type_register_static(&battery_type);
    virtio_pci_types_register(&battery_pci_type);
}

type_init(battery_register)
