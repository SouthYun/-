// server/services/rtmp_server.js
const NodeMediaServer = require('node-media-server');

const config = {
  rtmp: {
    port: 1935,
    chunk_size: 60000,
    gop_cache: true,
    ping: 30,
    ping_timeout: 60
  },
  http: {
    port: 8001,
    allow_origin: '*'
  }
};

const nms = new NodeMediaServer(config);
nms.run();

console.log('✅ RTMP server started: rtmp://0.0.0.0:1935/live/stream1');
