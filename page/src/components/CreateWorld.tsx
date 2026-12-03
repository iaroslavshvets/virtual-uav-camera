import {UploadOutlined} from '@ant-design/icons';
import type {UploadFile} from 'antd';
import {
  Alert,
  Button,
  Col,
  DatePicker,
  Divider,
  Form,
  Input,
  InputNumber,
  Modal,
  Row,
  Select,
  Spin,
  Typography,
  Upload,
} from 'antd';
import type {Dayjs} from 'dayjs';
import dayjs from 'dayjs';
import {useCallback, useEffect, useState} from 'react';
import type {
  CameraRecord,
  ImageryRelease,
  ImagerySettings,
  SettingsRecord,
} from '../api';
import {defaultSettings, reasonOf, startedCreation} from '../api';
import {useCreation} from '../hooks/useCreation';
import type {Look} from '../settings';
import {lookOf, lookWritten, todayInUtc} from '../settings';
import {ConditionControls} from './ConditionControls';
import {SensorControls} from './SensorControls';

const DAY = 'YYYY-MM-DD';
const A_RELEASE_BY_ITS_NUMBER = 'by_number';
const IMAGERY_ZOOM = 16;
const LARGEST_MAP_ZOOM = 24;
const HALF_ROW = 12;
const BETWEEN_FIELDS_PX = 16;
const FORM_WIDTH_PX = 760;

type ReleaseChoice = Exclude<ImageryRelease, number> | typeof A_RELEASE_BY_ITS_NUMBER;

type Picked = {
  route: UploadFile[];
  camera: CameraRecord;
  flight: SettingsRecord['flight'];
  source: ImagerySettings['source'];
  release: ReleaseChoice;
  releaseNumber: number | null;
  address: string;
  credit: string;
  largestZoom: number;
  season: Dayjs | null;
};

const SOURCES: {value: ImagerySettings['source']; label: string}[] = [
  {value: 'esri_wayback', label: 'Esri World Imagery Wayback'},
  {value: 'tile_server', label: 'A tile server'},
];

const RELEASES: {value: ReleaseChoice; label: string}[] = [
  {value: 'older_than_current', label: 'The one before the current picture'},
  {value: 'current', label: 'The current picture'},
  {value: A_RELEASE_BY_ITS_NUMBER, label: 'A release by its number'},
];

const keptInTheBrowser = () => false;

function picked(defaults: SettingsRecord): Partial<Picked> {
  const {imagery} = defaults;
  const release = imagery.source === 'esri_wayback' ? imagery.release : null;
  return {
    camera: defaults.camera,
    flight: defaults.flight,
    source: imagery.source,
    release:
      typeof release === 'number' || release === null
        ? A_RELEASE_BY_ITS_NUMBER
        : release,
    releaseNumber: typeof release === 'number' ? release : null,
    address: imagery.source === 'tile_server' ? imagery.address : '',
    credit: imagery.source === 'tile_server' ? imagery.credit : '',
    largestZoom:
      imagery.source === 'tile_server' ? imagery.largest_zoom : IMAGERY_ZOOM,
    season: defaults.season === null ? null : dayjs(defaults.season),
  };
}

function imageryOf(chosen: Picked): ImagerySettings {
  if (chosen.source === 'tile_server') {
    return {
      source: 'tile_server',
      address: chosen.address.trim(),
      credit: chosen.credit.trim(),
      largest_zoom: chosen.largestZoom,
    };
  }
  return {
    source: 'esri_wayback',
    release:
      chosen.release === A_RELEASE_BY_ITS_NUMBER
        ? Number(chosen.releaseNumber)
        : chosen.release,
  };
}

function settingsOf(
  defaults: SettingsRecord,
  chosen: Picked,
  look: Look,
): SettingsRecord {
  return {
    ...defaults,
    camera: chosen.camera,
    flight: {
      ...chosen.flight,
      ground_around_the_view_m: chosen.flight.ground_around_the_view_m ?? null,
    },
    imagery: imageryOf(chosen),
    season: chosen.season === null ? null : chosen.season.format(DAY),
    ...lookWritten(look),
  };
}

function routeOf(picked: UploadFile[]): File {
  const file = picked[0]?.originFileObj;
  if (file === undefined) {
    throw new Error('no route was picked');
  }
  return file;
}

function NumberField({
  name,
  label,
  unit,
  min,
  max,
}: {
  name: [string, string];
  label: string;
  unit: string;
  min: number;
  max?: number;
}) {
  return (
    <Col xs={24} sm={HALF_ROW}>
      <Form.Item name={name} label={label} rules={[{required: true}]}>
        <InputNumber min={min} max={max} suffix={unit} className="whole-width" />
      </Form.Item>
    </Col>
  );
}

function SettingsForm({
  defaults,
  look,
  onLook,
}: {
  defaults: SettingsRecord;
  look: Look;
  onLook: (look: Look) => void;
}) {
  const source = Form.useWatch('source');
  const release = Form.useWatch('release');
  return (
    <>
      <Form.Item
        name="route"
        label="Route"
        extra="A waypoints file, QGC WPL 110"
        valuePropName="fileList"
        getValueFromEvent={(chosen: {fileList: UploadFile[]}) =>
          chosen.fileList
        }
        rules={[{required: true, message: 'Pick the route'}]}
      >
        <Upload beforeUpload={keptInTheBrowser} maxCount={1}>
          <Button icon={<UploadOutlined />}>Choose a file</Button>
        </Upload>
      </Form.Item>
      <Divider titlePlacement="start">Camera</Divider>
      <Row gutter={BETWEEN_FIELDS_PX}>
        <NumberField
          name={['camera', 'field_of_view_deg']}
          label="Field of view"
          unit="°"
          min={1}
          max={179}
        />
        <NumberField
          name={['camera', 'tilt_down_from_horizontal_deg']}
          label="Tilt down from the horizon"
          unit="°"
          min={0}
          max={90}
        />
        <NumberField
          name={['camera', 'tilt_azimuth_deg']}
          label="Tilt azimuth from the nose"
          unit="°"
          min={-180}
          max={180}
        />
        <NumberField
          name={['camera', 'roll_about_boresight_deg']}
          label="Roll about the boresight"
          unit="°"
          min={-180}
          max={180}
        />
        <NumberField
          name={['camera', 'width_px']}
          label="Frame width"
          unit="px"
          min={1}
        />
        <NumberField
          name={['camera', 'height_px']}
          label="Frame height"
          unit="px"
          min={1}
        />
      </Row>
      <Divider titlePlacement="start">Flight</Divider>
      <Row gutter={BETWEEN_FIELDS_PX}>
        <NumberField
          name={['flight', 'off_route_m']}
          label="Off the route"
          unit="m"
          min={0}
        />
        <NumberField
          name={['flight', 'largest_roll_deg']}
          label="Largest roll"
          unit="°"
          min={0}
          max={89}
        />
        <Col xs={24} sm={HALF_ROW}>
          <Form.Item
            name={['flight', 'ground_around_the_view_m']}
            label="Ground around the view"
            extra="How far around the point the camera looks at the world holds ground; as far as the frame's corners see when left out"
          >
            <InputNumber min={1} suffix="m" className="whole-width" />
          </Form.Item>
        </Col>
      </Row>
      <Divider titlePlacement="start">Ground</Divider>
      <Row gutter={BETWEEN_FIELDS_PX}>
        <Col xs={24} sm={HALF_ROW}>
          <Form.Item name="source" label="Imagery source">
            <Select options={SOURCES} />
          </Form.Item>
        </Col>
        {source === 'esri_wayback' && (
          <Col xs={24} sm={HALF_ROW}>
            <Form.Item name="release" label="Imagery release">
              <Select options={RELEASES} />
            </Form.Item>
          </Col>
        )}
        {source === 'esri_wayback' && release === A_RELEASE_BY_ITS_NUMBER && (
          <Col xs={24} sm={HALF_ROW}>
            <Form.Item
              name="releaseNumber"
              label="Release number"
              rules={[{required: true, message: 'Name the release'}]}
            >
              <InputNumber min={1} className="whole-width" />
            </Form.Item>
          </Col>
        )}
        {source === 'tile_server' && (
          <>
            <Col xs={24}>
              <Form.Item
                name="address"
                label="Address"
                extra="Names the tile's {z}, {x} and {y}, or {-y} for rows counted from the south; https:// or file://"
                rules={[{required: true, message: "Give the tile server's address"}]}
              >
                <Input placeholder="https://tiles.example/{z}/{x}/{y}.png" />
              </Form.Item>
            </Col>
            <Col xs={24} sm={HALF_ROW}>
              <Form.Item
                name="credit"
                label="Credit"
                rules={[
                  {required: true, whitespace: true, message: 'Credit the imagery'},
                ]}
              >
                <Input />
              </Form.Item>
            </Col>
            <Col xs={24} sm={HALF_ROW}>
              <Form.Item
                name="largestZoom"
                label="Largest zoom"
                rules={[{required: true}]}
              >
                <InputNumber
                  min={IMAGERY_ZOOM}
                  max={LARGEST_MAP_ZOOM}
                  className="whole-width"
                />
              </Form.Item>
            </Col>
          </>
        )}
        <Col xs={24} sm={HALF_ROW}>
          <Form.Item
            name="season"
            label="Season"
            extra="The ground in the colour it had near this day; the imagery's own colour when left out"
          >
            <DatePicker className="whole-width" />
          </Form.Item>
        </Col>
      </Row>
      <Divider titlePlacement="start">Look</Divider>
      <ConditionControls
        conditions={look.conditions}
        lightStartsOn={defaults.season ?? todayInUtc()}
        onChange={conditions => onLook({...look, conditions})}
      />
      <Divider size="small" />
      <SensorControls
        sensor={look.sensor}
        onChange={sensor => onLook({...look, sensor})}
      />
    </>
  );
}

export function CreateWorld({
  onCreated,
}: {
  onCreated: (world: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [defaults, setDefaults] = useState<SettingsRecord | null>(null);
  const [trouble, setTrouble] = useState<string | null>(null);
  const [look, setLook] = useState<Look | null>(null);
  const [form] = Form.useForm<Picked>();
  const handOverTheCreated = useCallback(
    (world: string) => {
      setOpen(false);
      setDefaults(null);
      onCreated(world);
    },
    [onCreated],
  );
  const creation = useCreation(handOverTheCreated);

  useEffect(() => {
    if (!open || defaults !== null) {
      return;
    }
    defaultSettings()
      .then(found => {
        setDefaults(found);
        setLook(lookOf(found));
        setTrouble(null);
      })
      .catch(failure =>
        setTrouble(`The settings could not be read: ${reasonOf(failure)}`),
      );
  }, [open, defaults]);

  return (
    <>
      <Button type="primary" onClick={() => setOpen(true)}>
        Create a world
      </Button>
      <Modal
        title="Create a world"
        open={open}
        width={FORM_WIDTH_PX}
        okText="Create"
        cancelText="Close"
        okButtonProps={{disabled: defaults === null}}
        confirmLoading={creation.running}
        onOk={form.submit}
        onCancel={() => setOpen(false)}
        mask={{closable: false}}
        keyboard={false}
        destroyOnHidden
      >
        <Typography.Paragraph type="secondary">
          A world is the ground along a route: dated aerial imagery and the
          terrain under it, fetched from the web. Creating one takes a few
          minutes, and a world created before with the same route and settings
          is used again.
        </Typography.Paragraph>
        {defaults === null || look === null ? (
          trouble === null && <Spin />
        ) : (
          <Form
            form={form}
            layout="vertical"
            initialValues={picked(defaults)}
            disabled={creation.running}
            onFinish={chosen =>
              creation.start('Reading the route', async () =>
                startedCreation(
                  await routeOf(chosen.route).text(),
                  settingsOf(defaults, chosen, look),
                ),
              )
            }
          >
            <SettingsForm defaults={defaults} look={look} onLook={setLook} />
          </Form>
        )}
        {creation.said !== null && (
          <Alert type="info" showIcon title={creation.said} />
        )}
        {(creation.trouble ?? trouble) !== null && (
          <Alert type="error" showIcon title={creation.trouble ?? trouble} />
        )}
      </Modal>
    </>
  );
}
