import { makeHandler } from '../server/attendx-gateway-core.js';
export default makeHandler(fetch, process.env, 'assessment-sessions');
