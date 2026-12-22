/* A polyfill for browsers that don't support ligatures. */
/* The script tag referring to this file must be placed before the ending body tag. */

/* To provide support for elements dynamically added, this script adds
   method 'icomoonLiga' to the window object. You can pass element references to this method.
*/
(function () {
    'use strict';
    function supportsProperty(p) {
        var prefixes = ['Webkit', 'Moz', 'O', 'ms'],
            i,
            div = document.createElement('div'),
            ret = p in div.style;
        if (!ret) {
            p = p.charAt(0).toUpperCase() + p.substr(1);
            for (i = 0; i < prefixes.length; i += 1) {
                ret = prefixes[i] + p in div.style;
                if (ret) {
                    break;
                }
            }
        }
        return ret;
    }
    var icons;
    if (!supportsProperty('fontFeatureSettings')) {
        icons = {
            'cogs-gears': '&#xe995;',
            'angle-up': '&#xf106;',
            'angle-down': '&#xf107;',
            'angle-left': '&#xf104;',
            'angle-right': '&#xf105;',
            'rouble': '&#xf159;',
            'rub': '&#xf159;',
            'folder-open-o': '&#xf117;',
            'folder-closed-o': '&#xf116;',
            'print': '&#xf02f;',
            'management': '&#xe906;',
            'menu': '&#xe910;',
            'menu_open': '&#xe911;',
            'menu_book': '&#xe93a;',
            'file_download': '&#xe938;',
            'get_app': '&#xe938;',
            'phone': '&#xe932;',
            'local_phone': '&#xe932;',
            'check': '&#xe908;',
            'minus': '&#xe9df;',
            'plus': '&#xe9e0;',
            'list-number': '&#xe9bc;',
            'list-todo': '&#xe9bd;',
            'home': '&#xe913;',
            'house': '&#xe913;',
            'angles-left-solid': '&#xe94c;',
            'angles-right-solid': '&#xe94f;',
            'angles-up-solid': '&#xe94d;',
            'angles-down-solid': '&#xe94e;',
            'user-plus': '&#xe973;',
            'user-minus': '&#xe974;',
            'user-check': '&#xe975;',
            'arrow-down': '&#xe92c;',
            'arrow-left': '&#xe92d;',
            'arrow-thin': '&#xe950;',
            'arrow-up': '&#xe95c;',
          '0': 0
        };
        delete icons['0'];
        window.icomoonLiga = function (els) {
            var classes,
                el,
                i,
                innerHTML,
                key;
            els = els || document.getElementsByTagName('*');
            if (!els.length) {
                els = [els];
            }
            for (i = 0; ; i += 1) {
                el = els[i];
                if (!el) {
                    break;
                }
                classes = el.className;
                if (/icon-/.test(classes)) {
                    innerHTML = el.innerHTML;
                    if (innerHTML && innerHTML.length > 1) {
                        for (key in icons) {
                            if (icons.hasOwnProperty(key)) {
                                innerHTML = innerHTML.replace(new RegExp(key, 'g'), icons[key]);
                            }
                        }
                        el.innerHTML = innerHTML;
                    }
                }
            }
        };
        window.icomoonLiga();
    }
}());
