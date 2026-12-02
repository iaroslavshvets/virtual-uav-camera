import type {ThemeConfig} from 'antd';

export const ACCENT_COLOUR = '#2459d6';

export const LIGHT_THEME: ThemeConfig = {
  token: {
    colorPrimary: ACCENT_COLOUR,
    colorBgLayout: '#f5f6f8',
    borderRadius: 8,
  },
  components: {
    Layout: {headerBg: '#ffffff', headerPadding: '0 20px'},
  },
};
