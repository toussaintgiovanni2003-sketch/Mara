<?php

declare(strict_types=1);

use OpenEMR\Common\Acl\AclMain;
use OpenEMR\Menu\MenuEvent;

$eventDispatcher->addListener(MenuEvent::MENU_UPDATE, static function (MenuEvent $event): void {
    if (!AclMain::aclCheckCore('patients', 'med')) {
        return;
    }

    $menu = $event->getMenu();
    foreach ($menu as $item) {
        if ($item->menu_id !== 'repimg') {
            continue;
        }
        $item->children[] = (object) [
            'requirement' => 0,
            'target' => 'mod',
            'menu_id' => 'maraHealthWeeklyReport',
            'label' => xlt('MaRa Weekly Health Report'),
            'url' => '/interface/modules/custom_modules/oe-module-mara-health/public/index.php',
            'children' => [],
            'acl_req' => ['patients', 'med'],
            'global_req' => [],
        ];
        break;
    }
    $event->setMenu($menu);
});
